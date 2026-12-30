
package main

import (
	"context"
	"crypto/subtle"
	"encoding/json"
	"errors"
	"fmt"
	"log"
	"net/http"
	"os"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"time"

	dota2 "github.com/paralin/go-dota2"
	dotaevents "github.com/paralin/go-dota2/events"
	"github.com/paralin/go-steam"
	"github.com/paralin/go-steam/protocol/protobuf/unified"
	"github.com/sirupsen/logrus"
)

var steamClient *steam.Client
var dotaClient *dota2.Dota2

var connected atomic.Bool
var loggedOn atomic.Bool
var authBusy atomic.Bool
var gcReady atomic.Bool
var reconnectBusy atomic.Bool
var matchRequestBusy atomic.Bool

var stateMu sync.RWMutex
var authStatus = "starting"
var authMessage = "Starting Steam service"
var authError = ""
var guardCodeChannel chan string

func setStatus(status, message, err string) {
	stateMu.Lock()
	defer stateMu.Unlock()

	authStatus = status
	authMessage = message
	authError = err
}

func getStatus() map[string]interface{} {
	stateMu.RLock()
	defer stateMu.RUnlock()

	return map[string]interface{}{
		"status":           "online",
		"steam_connected":  connected.Load(),
		"steam_logged_on":  loggedOn.Load(),
		"dota_registered":  dotaClient != nil,
		"dota_gc_ready":    gcReady.Load(),
		"reconnect_busy":   reconnectBusy.Load(),
		"auth_status":      authStatus,
		"message":          authMessage,
		"error":            authError,
	}
}

func requireSecret(next http.HandlerFunc) http.HandlerFunc {
	return func(w http.ResponseWriter, r *http.Request) {
		secret := os.Getenv("STEAM_TEST_SECRET")
		user, password, ok := r.BasicAuth()

		if secret == "" || !ok || user != "admin" ||
			subtle.ConstantTimeCompare([]byte(password), []byte(secret)) != 1 {
			w.Header().Set("WWW-Authenticate", `Basic realm="Midway Steam Test"`)
			http.Error(w, "Unauthorized", http.StatusUnauthorized)
			return
		}

		w.Header().Set("Cache-Control", "no-store")
		next(w, r)
	}
}

func homeHandler(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodGet {
		http.Error(w, "Method not allowed", http.StatusMethodNotAllowed)
		return
	}

	w.Header().Set("Content-Type", "text/html; charset=utf-8")

	fmt.Fprint(w, `<!DOCTYPE html>
<html>
<head>
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Midway Steam Login</title>
<style>
body {
	font-family: Arial, sans-serif;
	background: #171717;
	color: #eee;
	max-width: 500px;
	margin: 35px auto;
	padding: 20px;
}
section {
	background: #242424;
	padding: 20px;
	border-radius: 10px;
	margin-bottom: 20px;
}
input, button {
	box-sizing: border-box;
	width: 100%;
	padding: 13px;
	margin-top: 10px;
	border-radius: 6px;
	border: 1px solid #555;
	font-size: 16px;
}
input { background: #111; color: white; }
button {
	background: #c99b42;
	color: #111;
	font-weight: bold;
	border: 0;
}
button:disabled {
	opacity: 0.5;
}
pre {
	white-space: pre-wrap;
	word-break: break-word;
}
#message {
	color: #e5bd69;
	white-space: pre-wrap;
}
</style>
</head>
<body>

<h2>Midway Steam Test</h2>

<section>
<h3>Steam connection</h3>
<button type="button" id="reconnectButton" onclick="reconnectSteam()">
Reconnect Steam
</button>
<p>Reconnect first if Steam has disconnected.</p>
</section>

<section>
<h3>Steam login</h3>
<form id="loginForm">
<input name="username" placeholder="Steam account login name" required>
<input name="password" type="password" placeholder="Steam password" required>
<button type="submit">Start Steam login</button>
</form>
</section>

<section>
<h3>Steam Guard</h3>
<p>Enter the email verification code when Steam requests it.</p>
<form id="guardForm">
<input name="code" placeholder="Steam Guard email code" required>
<button type="submit">Submit verification code</button>
</form>
</section>

<section>
<h3>Connection status</h3>
<pre id="status">Loading...</pre>
<p id="message"></p>
<button type="button" onclick="refreshStatus()">Refresh status</button>
</section>

<script>
async function refreshStatus() {
	try {
		const response = await fetch('/status');
		const data = await response.json();

		document.getElementById('status').textContent =
			JSON.stringify(data, null, 2);

		document.getElementById('reconnectButton').disabled =
			data.steam_connected || data.reconnect_busy;

	} catch (error) {
		document.getElementById('status').textContent =
			'Unable to read status';
	}
}

async function reconnectSteam() {
	const message = document.getElementById('message');
	const button = document.getElementById('reconnectButton');

	button.disabled = true;
	message.textContent = 'Reconnecting to Steam...';

	try {
		const response = await fetch('/reconnect', {
			method: 'POST'
		});

		const data = await response.json();

		message.textContent =
			data.message || data.error || data.status;

		await refreshStatus();

	} catch (error) {
		message.textContent = 'Reconnect failed: ' + error;
		button.disabled = false;
	}
}

document.getElementById('loginForm').addEventListener('submit', async function(e) {
	e.preventDefault();

	const form = new FormData(this);
	const message = document.getElementById('message');

	message.textContent = 'Starting Steam login...';

	try {
		const response = await fetch('/login', {
			method: 'POST',
			body: new URLSearchParams(form)
		});

		const data = await response.json();

		message.textContent =
			data.message || data.error || data.status;

		if (response.ok) {
			this.reset();
		}

		await refreshStatus();

	} catch (error) {
		message.textContent = 'Login request failed: ' + error;
	}
});

document.getElementById('guardForm').addEventListener('submit', async function(e) {
	e.preventDefault();

	const form = new FormData(this);
	const message = document.getElementById('message');

	message.textContent = 'Submitting Steam Guard code...';

	try {
		const response = await fetch('/guard-code', {
			method: 'POST',
			body: new URLSearchParams(form)
		});

		const data = await response.json();

		message.textContent =
			data.message || data.error || data.status;

		if (response.ok) {
			this.reset();
		}

		await refreshStatus();

	} catch (error) {
		message.textContent = 'Code submission failed: ' + error;
	}
});

refreshStatus();
setInterval(refreshStatus, 4000);
</script>

</body>
</html>`)
}

func statusHandler(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Content-Type", "application/json")
	json.NewEncoder(w).Encode(getStatus())
}

func reconnectHandler(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodPost {
		http.Error(w, "Method not allowed", http.StatusMethodNotAllowed)
		return
	}

	if !reconnectBusy.CompareAndSwap(false, true) {
		http.Error(w, "Reconnect already in progress", http.StatusConflict)
		return
	}

	if steamClient.Connected() {
		reconnectBusy.Store(false)
		http.Error(w, "Steam is already connected", http.StatusConflict)
		return
	}

	if authBusy.Load() {
		reconnectBusy.Store(false)
		http.Error(w, "A Steam login attempt is still running", http.StatusConflict)
		return
	}

	log.Println("Manual Steam reconnect requested")

	connected.Store(false)
	loggedOn.Store(false)
	gcReady.Store(false)

	setStatus(
		"reconnecting",
		"Reconnecting to Steam CM",
		"",
	)

	w.Header().Set("Content-Type", "application/json")

	json.NewEncoder(w).Encode(map[string]string{
		"status":  "reconnecting",
		"message": "Steam reconnection started. Wait for the connection status to update.",
	})

	go func() {
		defer reconnectBusy.Store(false)

		endpoint := steamClient.Connect()

		log.Printf("Steam reconnect initiated: %s", endpoint)
	}()
}

func loginHandler(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodPost {
		http.Error(w, "Method not allowed", http.StatusMethodNotAllowed)
		return
	}

	if !connected.Load() {
		http.Error(w, "Steam CM is not connected yet. Reconnect first.", http.StatusServiceUnavailable)
		return
	}

	if !authBusy.CompareAndSwap(false, true) {
		http.Error(w, "A login attempt is already running", http.StatusConflict)
		return
	}

	if loggedOn.Load() {
		authBusy.Store(false)
		http.Error(w, "Steam is already logged in", http.StatusConflict)
		return
	}

	if err := r.ParseForm(); err != nil {
		authBusy.Store(false)
		http.Error(w, "Invalid form", http.StatusBadRequest)
		return
	}

	username := strings.TrimSpace(r.FormValue("username"))
	password := r.FormValue("password")

	if username == "" || password == "" {
		authBusy.Store(false)
		http.Error(w, "Username and password are required", http.StatusBadRequest)
		return
	}

	codeChannel := make(chan string, 1)

	stateMu.Lock()
	guardCodeChannel = codeChannel
	stateMu.Unlock()

	setStatus("authenticating", "Authenticating with Steam", "")

	go performLogin(username, password, codeChannel)

	w.Header().Set("Content-Type", "application/json")

	json.NewEncoder(w).Encode(map[string]string{
		"status":  "login_started",
		"message": "Steam login started. Refresh the status below.",
	})
}

func performLogin(username, password string, codeChannel chan string) {
	defer func() {
		password = ""
	}()

	ctx, cancel := context.WithTimeout(context.Background(), 10*time.Minute)
	defer cancel()

	details := &steam.LogOnDetails{
		Username:               username,
		Password:               password,
		DeviceFriendlyName:     "Midway Tracker",
		ShouldRememberPassword: false,

		ConfirmSteamGuard: func(
			ctx context.Context,
			confirmations []steam.SteamGuardConfirmation,
		) (string, unified.EAuthSessionGuardType, error) {

			if len(confirmations) == 0 {
				return "", 0, errors.New(
					"Steam requested verification but supplied no confirmation details",
				)
			}

			confirmation := confirmations[0]

			setStatus(
				"steam_guard_required",
				"Steam Guard email code required. Check your email.",
				"",
			)

			select {
			case code := <-codeChannel:
				setStatus(
					"verifying_guard_code",
					"Verifying Steam Guard code",
					"",
				)

				return code, confirmation.Type, nil

			case <-ctx.Done():
				return "", 0, ctx.Err()
			}
		},
	}

	log.Println("Starting Steam authentication")

	err := steamClient.Auth.LogOn(ctx, details)

	if err != nil {
		log.Printf("Steam authentication failed: %v", err)

		authBusy.Store(false)

		setStatus(
			"login_failed",
			"Steam authentication failed",
			err.Error(),
		)

		return
	}

	setStatus(
		"login_request_sent",
		"Authentication accepted. Waiting for Steam login confirmation.",
		"",
	)

	log.Println("Steam authentication request completed")
}

func guardCodeHandler(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodPost {
		http.Error(w, "Method not allowed", http.StatusMethodNotAllowed)
		return
	}

	if err := r.ParseForm(); err != nil {
		http.Error(w, "Invalid form", http.StatusBadRequest)
		return
	}

	code := strings.TrimSpace(r.FormValue("code"))

	if code == "" {
		http.Error(w, "Steam Guard code is required", http.StatusBadRequest)
		return
	}

	stateMu.RLock()
	channel := guardCodeChannel
	currentStatus := authStatus
	stateMu.RUnlock()

	if channel == nil || currentStatus != "steam_guard_required" {
		http.Error(
			w,
			"Steam is not currently waiting for a Guard code",
			http.StatusConflict,
		)
		return
	}

	select {
	case channel <- code:
		w.Header().Set("Content-Type", "application/json")

		json.NewEncoder(w).Encode(map[string]string{
			"status":  "code_submitted",
			"message": "Steam Guard code submitted",
		})

	default:
		http.Error(
			w,
			"A code has already been submitted",
			http.StatusConflict,
		)
	}
}

func matchDetailsHandler(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodGet {
		http.Error(w, "Method not allowed", http.StatusMethodNotAllowed)
		return
	}

	idText := strings.TrimPrefix(r.URL.Path, "/match-details/")

	matchID, err := strconv.ParseUint(idText, 10, 64)

	if err != nil || matchID == 0 {
		http.Error(w, "Invalid match ID", http.StatusBadRequest)
		return
	}

	if !loggedOn.Load() || !gcReady.Load() {
		http.Error(
			w,
			"Steam login or Dota GC session is not ready",
			http.StatusServiceUnavailable,
		)
		return
	}

	if !matchRequestBusy.CompareAndSwap(false, true) {
		http.Error(
			w,
			"Another match request is running",
			http.StatusConflict,
		)
		return
	}

	defer matchRequestBusy.Store(false)

	ctx, cancel := context.WithTimeout(r.Context(), 35*time.Second)
	defer cancel()

	log.Printf("Requesting GC match details: %d", matchID)

	resp, err := dotaClient.RequestMatchDetails(ctx, matchID)

	if err != nil {
		log.Printf("GC match details request failed: %v", err)

		http.Error(
			w,
			"GC match details request failed: "+err.Error(),
			http.StatusBadGateway,
		)

		return
	}

	if resp == nil {
		http.Error(
			w,
			"GC returned an empty response",
			http.StatusBadGateway,
		)
		return
	}

	matchText := ""

	if resp.GetMatch() != nil {
		matchText = fmt.Sprintf("%+v", resp.GetMatch())
	}

	w.Header().Set("Content-Type", "application/json")

	json.NewEncoder(w).Encode(map[string]interface{}{
		"status":        "success",
		"match_id":      matchID,
		"gc_result":     resp.GetResult(),
		"match_found":   matchText != "",
		"match_details": matchText,
	})
}

func main() {
	log.Println("Starting Midway Go Steam service")

	if os.Getenv("STEAM_TEST_SECRET") == "" {
		log.Fatal("STEAM_TEST_SECRET environment variable is missing")
	}

	logger := logrus.New()
	logger.SetLevel(logrus.InfoLevel)

	steamClient = steam.NewClient()

	// Register Dota before connecting to Steam.
	dotaClient = dota2.New(steamClient, logger)

	// Continuously consume Steam and Dota events.
	go func() {
		for event := range steamClient.Events() {
			switch e := event.(type) {

			case *steam.ConnectedEvent:
				connected.Store(true)

				setStatus(
					"connected",
					"Steam CM connected. You can log in.",
					"",
				)

				log.Println("Steam CM connected")

			case *steam.DisconnectedEvent:
				connected.Store(false)
				loggedOn.Store(false)
				gcReady.Store(false)
				authBusy.Store(false)

				setStatus(
					"disconnected",
					"Steam disconnected. Use Reconnect Steam.",
					"",
				)

				log.Println("Steam disconnected")

			case *steam.LoggedOnEvent:
				loggedOn.Store(true)
				gcReady.Store(false)
				authBusy.Store(false)

				setStatus(
					"starting_dota_gc",
					"Steam login successful. Starting Dota Game Coordinator.",
					"",
				)

				log.Println("Steam login successful")

				dotaClient.SetPlaying(true)
				dotaClient.SayHello()

				log.Println("Dota GC hello sent")
				
			case *steam.SteamFailureEvent:
				log.Printf("Steam failure response: result=%v, numeric=%d", e.Result, e.Result)
				setStatus("steam_failure", "Steam rejected or could not complete CM login", fmt.Sprintf("Result: %v (%d)", e.Result, e.Result))
							
			case *steam.LogOnFailedEvent:
				loggedOn.Store(false)
				gcReady.Store(false)
				authBusy.Store(false)

				log.Printf("Steam login failed: %v", e.Err)

				setStatus(
					"login_failed",
					"Steam rejected the login",
					fmt.Sprint(e.Err),
				)

			case *dotaevents.ClientWelcomed:
				gcReady.Store(true)

				setStatus(
					"dota_gc_ready",
					"Dota Game Coordinator session is ready",
					"",
				)

				log.Println("Dota GC welcomed the client")

			case steam.FatalErrorEvent:
				connected.Store(false)
				loggedOn.Store(false)
				gcReady.Store(false)
				authBusy.Store(false)

				log.Printf("Steam fatal error: %v", e)

				setStatus(
					"connection_error",
					"Steam connection error. Use Reconnect Steam.",
					fmt.Sprint(e),
				)

			case error:
				log.Printf("Steam error: %v", e)

			default:
				log.Printf("Steam event: %T", event)
			}
		}
	}()

	http.HandleFunc("/", requireSecret(homeHandler))
	http.HandleFunc("/status", requireSecret(statusHandler))
	http.HandleFunc("/login", requireSecret(loginHandler))
	http.HandleFunc("/guard-code", requireSecret(guardCodeHandler))
	http.HandleFunc("/reconnect", requireSecret(reconnectHandler))
	http.HandleFunc("/match-details/", requireSecret(matchDetailsHandler))

	port := os.Getenv("PORT")

	if port == "" {
		port = "8080"
	}

	// Initial Steam connection.
	endpoint := steamClient.Connect()

	log.Println("Initial Steam connection started:", endpoint)
	log.Println("HTTP server listening on port", port)

	log.Fatal(http.ListenAndServe(":"+port, nil))
}
