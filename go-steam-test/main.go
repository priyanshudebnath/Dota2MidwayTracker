
package main

import (
	"encoding/json"
	"log"
	"net/http"
	"os"
	"sync/atomic"

	dota2 "github.com/paralin/go-dota2"
	"github.com/paralin/go-steam"
	"github.com/sirupsen/logrus"
)

var steamClient *steam.Client
var dotaClient *dota2.Dota2

var connected atomic.Bool
var loggedOn atomic.Bool

func healthHandler(w http.ResponseWriter, r *http.Request) {
	w.Header().Set("Content-Type", "application/json")

	json.NewEncoder(w).Encode(map[string]interface{}{
		"status":           "online",
		"steam_connected":  connected.Load(),
		"steam_logged_on":  loggedOn.Load(),
		"dota_registered": dotaClient != nil,
	})
}

func main() {
	log.Println("Starting Midway Go Steam service")

	logger := logrus.New()
	logger.SetLevel(logrus.InfoLevel)

	// Create Steam client.
	steamClient = steam.NewClient()

	// Register Dota handler before connecting.
	dotaClient = dota2.New(steamClient, logger)

	// Consume Steam events continuously.
	go func() {
		for event := range steamClient.Events() {
			switch e := event.(type) {

			case *steam.ConnectedEvent:
				connected.Store(true)
				log.Println("Steam CM connected")

			case *steam.DisconnectedEvent:
				connected.Store(false)
				loggedOn.Store(false)
				log.Println("Steam disconnected")

			case *steam.LoggedOnEvent:
				loggedOn.Store(true)
				log.Println("Steam login successful")

			case steam.FatalErrorEvent:
				connected.Store(false)
				loggedOn.Store(false)
				log.Printf("Steam fatal error: %v", e)

			case error:
				log.Printf("Steam error: %v", e)

			default:
				log.Printf("Steam event: %T", event)
			}
		}
	}()

	http.HandleFunc("/health", healthHandler)

	port := os.Getenv("PORT")
	if port == "" {
		port = "8080"
	}

	// Start the Steam connection.
	steamClient.Connect()

	log.Println("HTTP server listening on port", port)

	log.Fatal(http.ListenAndServe(":"+port, nil))
}
