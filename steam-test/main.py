
import asyncio
import hmac
import os

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel
from pysteam import SteamClient

app = FastAPI(title="Midway Steam Test")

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
    <html>
    <head>
    <meta name="viewport" content="width=device-width, initial-scale=1">
    <title>Midway Steam Test</title>
    </head>
    <body style="background:#171717;color:white;font-family:Arial;padding:20px">
    <h2>Midway Steam Test</h2>
    <input id="secret" type="password" placeholder="Test service secret"><br><br>
    <input id="username" placeholder="Steam username"><br><br>
    <input id="password" type="password" placeholder="Steam password"><br><br>
    <button onclick="startLogin()">Sign in</button>
    <div id="guard" style="display:none">
    <h3>Steam Guard</h3>
    <input id="code" placeholder="Email code">
    <button onclick="sendCode()">Submit code</button>
    </div>
    <pre id="status">Not connected</pre>
    <script>
    function headers() {
        return {
            "Content-Type":"application/json",
            "X-Test-Secret":document.getElementById("secret").value
        };
    }

    async function startLogin() {
        const response = await fetch("/api/login/start", {
            method:"POST",
            headers:headers(),
            body:JSON.stringify({
                username:document.getElementById("username").value,
                password:document.getElementById("password").value
            })
        });
        document.getElementById("password").value = "";
        document.getElementById("status").textContent =
            await response.text();
        poll();
    }

    async function sendCode() {
        const response = await fetch("/api/login/guard", {
            method:"POST",
            headers:headers(),
            body:JSON.stringify({
                code:document.getElementById("code").value
            })
        });
        document.getElementById("status").textContent =
            await response.text();
    }

    async function poll() {
        while (true) {
            const response = await fetch("/api/status", {
                headers:headers()
            });
            const data = await response.json();
            document.getElementById("status").textContent =
                JSON.stringify(data, null, 2);

            document.getElementById("guard").style.display =
                data.status === "awaiting_guard" ? "block" : "none";

            if (data.status === "connected" || data.status === "failed") {
                break;
            }
            await new Promise(resolve => setTimeout(resolve, 2000));
        }
    }
    </script>
    </body>
    </html>
    """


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
        await client.aclose()


async def perform_login(username, password):
    global steam_client, guard_future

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
            code = await asyncio.wait_for(guard_future, timeout=180)

            stage = "Submitting Steam Guard code"
            await session.submit_guard_code(code, code_type=2)

            stage = "Waiting for Steam authentication"
            tokens = await session.wait_for_tokens(timeout=180)

        stage = "Establishing Steam client session"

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

    if login_state["status"] in ["connecting", "awaiting_guard"]:
        raise HTTPException(status_code=409, detail="Login already in progress.")

    if steam_client is not None:
        await steam_client.aclose()

    login_task = asyncio.create_task(
        perform_login(data.username, data.password)
    )

    return {"status": "started", "message": "Login started."}


@app.post("/api/login/guard")
async def submit_guard(
    data: GuardRequest,
    x_test_secret: str = Header(default="")
):
    verify_secret(x_test_secret)

    if guard_future is None or guard_future.done():
        raise HTTPException(status_code=409, detail="No active Guard challenge.")

    guard_future.set_result(data.code.strip())

    return {"status": "submitted", "message": "Code submitted."}


@app.get("/api/status")
def get_status(x_test_secret: str = Header(default="")):
    verify_secret(x_test_secret)
    return login_state

@app.get("/test-auth-init")
async def test_auth_init():
    client = SteamClient()

    try:
        result = await client.auth.begin_qr(
            device_name="Midway Tracker Test"
        )

        return {
            "status": "success",
            "message": "Steam QR authentication initialized.",
            "session_type": type(result).__name__
        }

    except Exception as exc:
        return {
            "status": "failed",
            "error": type(exc).__name__,
            "details": str(exc)
        }

    finally:
        await client.aclose()

@app.get("/inspect-auth")
async def inspect_auth():
    import inspect
    from pysteam import SteamClient

    results = {}

    try:
        results["client_connect"] = inspect.getsource(
            SteamClient.connect
        )
    except Exception as exc:
        results["client_connect"] = str(exc)

    try:
        results["begin_credentials"] = inspect.getsource(
            SteamClient.auth.fget
        )
    except Exception as exc:
        results["auth_property"] = str(exc)

    try:
        from pysteam.auth import AuthenticationClient

        results["auth_class"] = inspect.getsource(
            AuthenticationClient
        )
    except Exception as exc:
        results["auth_class"] = str(exc)

    return results
