
import asyncio
import hmac
import os

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from pysteam import SteamClient


app = FastAPI(
    title="Midway Steam Test",
    description="Dedicated Steam authentication test"
)

login_state = {
    "status": "not_started",
    "message": "Not connected",
    "steam_id": None,
    "account_name": None
}

steam_client = None
login_task = None
guard_future = None


def verify_secret(secret):
    expected = os.getenv("STEAM_TEST_SECRET", "")

    if not expected or not hmac.compare_digest(secret or "", expected):
        raise HTTPException(status_code=403, detail="Access denied")


class LoginRequest(BaseModel):
    username: str
    password: str


class GuardRequest(BaseModel):
    code: str


@app.get("/", response_class=HTMLResponse)
def home():
    return """
    <!DOCTYPE html>
    <html>
    <head>
        <meta name="viewport" content="width=device-width, initial-scale=1">
        <title>Midway Steam Test</title>
        <style>
            body {
                background: #171717;
                color: #eee;
                font-family: Arial;
                padding: 20px;
                max-width: 480px;
                margin: auto;
            }
            input, button {
                box-sizing: border-box;
                width: 100%;
                padding: 13px;
                margin: 7px 0;
                border-radius: 6px;
                border: 1px solid #555;
                background: #292929;
                color: white;
            }
            button {
                background: #b58b35;
                color: black;
                font-weight: bold;
                border: none;
            }
            #guardSection {
                display: none;
            }
            #status {
                margin-top: 20px;
                padding: 14px;
                background: #292929;
                border-radius: 6px;
                white-space: pre-wrap;
                overflow-wrap: anywhere;
            }
        </style>
    </head>
    <body>
        <h2>Midway Steam Test</h2>
        <p>Dedicated Steam account authentication</p>

        <label>Test service secret</label>
        <input id="secret" type="password" autocomplete="off">

        <label>Steam account name</label>
        <input id="username" autocomplete="username">

        <label>Steam password</label>
        <input id="password" type="password"
               autocomplete="current-password">

        <button onclick="startLogin()">Sign in to Steam</button>

        <div id="guardSection">
            <h3>Steam Guard</h3>
            <p>Enter the code sent to your Steam account email.</p>
            <input id="guardCode" autocomplete="one-time-code"
                   placeholder="Steam Guard code">
            <button onclick="submitCode()">Verify code</button>
        </div>

        <div id="status">Status: Not connected</div>

        <script>
            let polling = false;

            function headers() {
                return {
                    "Content-Type": "application/json",
                    "X-Test-Secret":
                        document.getElementById("secret").value
                };
            }

            async function startLogin() {
                const username =
                    document.getElementById("username").value;
                const password =
                    document.getElementById("password").value;

                if (!username || !password) {
                    alert("Enter your Steam username and password.");
                    return;
                }

                document.getElementById("status").textContent =
                    "Starting Steam login...";

                document.getElementById("guardSection").style.display =
                    "none";

                try {
                    const response = await fetch("/api/login/start", {
                        method: "POST",
                        headers: headers(),
                        body: JSON.stringify({username, password})
                    });

                    const result = await response.json();

                    if (!response.ok) {
                        document.getElementById("status").textContent =
                            result.detail || "Login could not start.";
                        return;
                    }

                    document.getElementById("password").value = "";
                    pollStatus();

                } catch (error) {
                    document.getElementById("status").textContent =
                        "Request failed: " + error.message;
                }
            }

            async function submitCode() {
                const code =
                    document.getElementById("guardCode").value;

                try {
                    const response = await fetch("/api/login/guard", {
                        method: "POST",
                        headers: headers(),
                        body: JSON.stringify({code})
                    });

                    const result = await response.json();

                    document.getElementById("status").textContent =
                        result.message || result.detail || "Code submitted.";

                    if (response.ok) {
                        document.getElementById("guardCode").value = "";
                        document.getElementById("guardSection").style.display =
                            "none";
                    }

                } catch (error) {
                    document.getElementById("status").textContent =
                        "Request failed: " + error.message;
                }
            }

            async function pollStatus() {
                if (polling) return;
                polling = true;

                while (true) {
                    try {
                        const response = await fetch("/api/status", {
                            headers: headers()
                        });

                        const result = await response.json();

                        if (!response.ok) {
                            document.getElementById("status").textContent =
                                result.detail || "Status request failed.";
                            break;
                        }

                        document.getElementById("status").textContent =
                            result.message +
                            (result.steam_id
                                ? "\\nSteam ID: " + result.steam_id
                                : "");

                        if (result.status === "awaiting_guard") {
                            document.getElementById("guardSection")
                                .style.display = "block";
                        }

                        if (["connected", "failed"].includes(result.status)) {
                            break;
                        }

                        await new Promise(
                            resolve => setTimeout(resolve, 2000)
                        );

                    } catch (error) {
                        document.getElementById("status").textContent =
                            "Connection error: " + error.message;
                        break;
                    }
                }

                polling = false;
            }
        </script>
    </body>
    </html>
    """


async def perform_login(username, password):
    global steam_client
    global guard_future

    client = SteamClient()
    stage = "Creating Steam client"

    try:
        login_state.update({
            "status": "connecting",
            "message": "Contacting Steam...",
            "steam_id": None,
            "account_name": None
        })

        stage = "Starting Steam authentication"

        session = await client.auth.begin_credentials(
            username,
            password,
            remember_login=False,
            device_name="Midway Tracker Test"
        )

        stage = "Checking Steam authentication"

        tokens = await session.poll()

        if tokens is None:
            if 2 not in session.allowed_confirmations:
                raise RuntimeError(
                    "Email code not offered. Available methods: "
                    + str(session.allowed_confirmations)
                )

            login_state.update({
                "status": "awaiting_guard",
                "message": "Waiting for Steam Guard email code."
            })

            guard_future = asyncio.get_running_loop().create_future()

            code = await asyncio.wait_for(
                guard_future,
                timeout=180
            )

            stage = "Submitting Steam Guard code"

            await session.submit_guard_code(
                code,
                code_type=2
            )

            stage = "Waiting for Steam authentication"

            tokens = await session.wait_for_tokens(timeout=180)

        stage = "Establishing Steam client session"

        login_state.update({
            "status": "connecting",
            "message": "Authentication received. Connecting..."
        })

        await client.logon(
            tokens.refresh_token,
            account_name=tokens.account_name or username,
            steam_id=tokens.steam_id
        )

        steam_client = client

        login_state.update({
            "status": "connected",
            "message": "Steam account successfully connected!",
            "steam_id": tokens.steam_id,
            "account_name": tokens.account_name or username
        })

    except Exception as exc:
        login_state.update({
            "status": "failed",
            "message": (
                "Failed during: " + stage
                + "\nError: " + type(exc).__name__
                + "\nDetails: " + str(exc)
            )
        })

        try:
            await client.aclose()
        except Exception:
            pass

    finally:
        guard_future = None


@app.post("/api/login/start")
async def start_login(
    data: LoginRequest,
    x_test_secret: str = Header(default="")
):
    global login_task

    verify_secret(x_test_secret)

    if login_state["status"] in [
        "connecting", "awaiting_guard"
    ]:
        raise HTTPException(
            status_code=409,
            detail="A login is already in progress."
        )

    if steam_client is not None:
        await steam_client.aclose()

    login_task = asyncio.create_task(
        perform_login(data.username, data.password)
    )

    return {
        "status": "started",
        "message": "Steam login started."
    }


@app.post("/api/login/guard")
async def submit_guard(
    data: GuardRequest,
    x_test_secret: str = Header(default="")
):
    verify_secret(x_test_secret)

    if login_state["status"] != "awaiting_guard":
        raise HTTPException(
            status_code=409,
            detail="Steam is not waiting for a Guard code."
        )

    if guard_future is None or guard_future.done():
        raise HTTPException(
            status_code=409,
            detail="No active Guard challenge."
        )

    code = data.code.strip()

    if not code or len(code) > 20:
        raise HTTPException(
            status_code=400,
            detail="Invalid code."
        )

    guard_future.set_result(code)

    login_state.update({
        "status": "connecting",
        "message": "Steam Guard code submitted. Waiting for Steam..."
    })

    return {
        "status": "submitted",
        "message": "Code submitted."
    }


@app.get("/api/status")
async def get_status(
    x_test_secret: str = Header(default="")
):
    verify_secret(x_test_secret)
    return login_state


@app.get("/health")
def health():
    return {
        "status": "online",
        "steam_connected": steam_client is not None
    }

@app.get("/test-connection")
async def test_connection():
    client = SteamClient()

    try:
        await client.connect()

        return {
            "status": "success",
            "message": "Steam CM connection established."
        }

    except Exception as exc:
        return {
            "status": "failed",
            "error": type(exc).__name__,
            "details": str(exc)
        }

    finally:
        await client.acl
        ose()
