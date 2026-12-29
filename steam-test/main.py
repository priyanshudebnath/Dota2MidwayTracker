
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
    global steam_client
    global guard_future

    client = SteamClient()
    stage = "Creating Steam client"

    try:
        login_state.update({
            "status": "connecting",
            "message": "Connecting to Steam...",
            "steam_id": None,
            "account_name": None
        })

        # STEP 1: Establish Steam CM connection
        stage = "Connecting to Steam CM"
        await client.connect()

        # STEP 2: Begin authentication
        stage = "Starting Steam authentication"

        session = await client.auth.begin_credentials(
            username,
            password,
            remember_login=False,
            device_name="Midway Tracker Test"
        )

        # STEP 3: Check authentication response
        stage = "Checking Steam authentication"
        tokens = await session.poll()

        # STEP 4: Handle email Steam Guard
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

            tokens = await session.wait_for_tokens(
                timeout=180
            )

        # STEP 5: Establish authenticated Steam session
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
    await client.connect()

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
    from pysteam.accounts.auth import AuthenticationClient

    results = {}

    for method_name in [
        "begin_credentials",
        "begin_qr"
    ]:
        try:
            method = getattr(AuthenticationClient, method_name)
            results[method_name] = inspect.getsource(method)
        except Exception as exc:
            results[method_name] = str(exc)

    try:
        results["auth_init"] = inspect.getsource(
            AuthenticationClient.__init__
        )
    except Exception as exc:
        results["auth_init"] = str(exc)

    return results

@app.get("/inspect-protobuf")
async def inspect_protobuf():
    import pkgutil
    import pysteam

    modules = []

    for module in pkgutil.walk_packages(
        pysteam.__path__,
        prefix="pysteam."
    ):
        name = module.name.lower()

        if any(word in name for word in [
            "dota",
            "gc",
            "proto",
            "coordinator"
        ]):
            modules.append(module.name)

    return {
        "status": "success",
        "matching_modules": modules
    }


@app.get("/inspect-playing")
async def inspect_playing():
    import importlib
    import inspect

    module_names = [
        "pysteam.proto.steammessages_clientserver_pb2",
        "pysteam.proto.steammessages_clientserver_2_pb2",
        "pysteam.proto.enums_clientserver_pb2"
    ]

    results = {}

    for module_name in module_names:
        try:
            module = importlib.import_module(module_name)
            matches = {}

            for name in dir(module):
                if "GamesPlayed" in name or "GamePlayed" in name:
                    obj = getattr(module, name)

                    try:
                        matches[name] = str(
                            obj.DESCRIPTOR.fields_by_name.keys()
                        )
                    except Exception:
                        matches[name] = str(obj)

            results[module_name] = matches

        except Exception as exc:
            results[module_name] = str(exc)

    return results


@app.get("/test-dota-gc")
async def test_dota_gc():
    import struct

    from pysteam.protocol import encode_packet
    from pysteam.proto.steammessages_base_pb2 import CMsgProtoBufHeader
    from pysteam.proto.steammessages_clientserver_2_pb2 import CMsgGCClient

    if steam_client is None or login_state["status"] != "connected":
        return {
            "status": "failed",
            "message": "Sign in first."
        }

    results = {
        "steps": [],
        "responses": []
    }

    try:
        # Step 1: Clear old events.
        cleared = 0

        while not steam_client._events.empty():
            try:
                steam_client._events.get_nowait()
                cleared += 1
            except asyncio.QueueEmpty:
                break

        results["steps"].append({
            "step": "Clear events",
            "cleared": cleared
        })

        # Step 2: Tell Steam Dota 2 is running.
        games_played_payload = (
            b"\x0a\x09\x11" + struct.pack("<Q", 570)
        )

        await steam_client.send(
            742,
            games_played_payload
        )

        results["steps"].append({
            "step": "ClientGamesPlayed",
            "status": "sent"
        })

        await asyncio.sleep(5)

        # Step 3: Build the Dota ClientHello GC message.
        gc_message = CMsgGCClient(
            appid=570,
            msgtype=0x80000000 | 4006,
            payload=b"\x38\x01"
        )

        # Explicitly set Dota routing in the Steam packet header.
        header = CMsgProtoBufHeader()

        if steam_client.steam_id is not None:
            header.steamid = steam_client.steam_id

        if steam_client.session_id is not None:
            header.client_sessionid = steam_client.session_id

        header.routing_appid = 570

        # Send using the SDK's packet encoder.
        async with steam_client._send_lock:
            await steam_client._ws.send(
                encode_packet(
                    5452,
                    gc_message,
                    header
                )
            )

        results["steps"].append({
            "step": "Routed ClientHello",
            "status": "sent",
            "appid": 570,
            "routing_appid": 570,
            "message_type": 4006,
            "payload": "3801"
        })

        # Step 4: Listen for responses.
        for attempt in range(10):
            try:
                packet = await steam_client.recv_packet(timeout=3)

                entry = {
                    "emsg": packet.emsg,
                    "body_length": len(packet.body),
                    "body_preview": packet.body[:100].hex()
                }

                if packet.emsg == 5457:
                    gc = CMsgGCClient()
                    gc.ParseFromString(packet.body)

                    entry["appid"] = gc.appid
                    entry["message_type"] = (
                        gc.msgtype & 0x7FFFFFFF
                    )
                    entry["payload_length"] = len(gc.payload)
                    entry["payload_preview"] = (
                        gc.payload[:100].hex()
                    )

                results["responses"].append(entry)

            except Exception as exc:
                results["steps"].append({
                    "step": "Receive",
                    "attempt": attempt + 1,
                    "error": type(exc).__name__,
                    "details": str(exc)
                })
                break

        results["packets_received"] = len(
            results["responses"]
        )

        return {
            "status": "success",
            "results": results
        }

    except Exception as exc:
        return {
            "status": "failed",
            "error": type(exc).__name__,
            "details": str(exc),
            "results": results
        }


@app.get("/inspect-dispatch")
async def inspect_dispatch():
    import inspect

    results = {}

    methods = [
        "_dispatch_wire",
        "_dispatch",
        "recv_packet",
        "recv_gc",
        "_receive_loop",
        "_open_socket"
    ]

    for name in methods:
        try:
            method = getattr(SteamClient, name)
            results[name] = inspect.getsource(method)
        except Exception as exc:
            results[name] = (
                type(exc).__name__ + ": " + str(exc)
            )

    return {
        "status": "success",
        "results": results
    }

@app.get("/inspect-dispatch-handler")
async def inspect_dispatch_handler():
    import inspect

    results = {}

    for name in [
        "_dispatch",
        "recv_gc"
    ]:
        try:
            method = getattr(SteamClient, name)
            results[name] = inspect.getsource(method)
        except Exception as exc:
            results[name] = (
                type(exc).__name__ + ": " + str(exc)
            )

    return {
        "status": "success",
        "results": results
    }

@app.get("/inspect-routing")
async def inspect_routing():
    import sys

    found = []

    for module_name, module in list(sys.modules.items()):
        if not module_name.startswith("pysteam"):
            continue

        if module is None:
            continue

        cls = getattr(module, "CMsgProtoBufHeader", None)

        if cls is not None:
            try:
                fields = [
                    {
                        "name": field.name,
                        "number": field.number,
                        "type": field.type
                    }
                    for field in cls.DESCRIPTOR.fields
                ]

                found.append({
                    "module": module_name,
                    "fields": fields
                })
            except Exception as exc:
                found.append({
                    "module": module_name,
                    "error": str(exc)
                })

    return {
        "status": "success",
        "header_classes_found": len(found),
        "headers": found,
        "routing_appid_exists": any(
            field["name"] == "routing_appid"
            for item in found
            for field in item.get("fields", [])
        )
    }

@app.get("/inspect-encoder")
async def inspect_encoder():
    import inspect
    import pysteam.client as client_module

    encoder = client_module.encode_packet

    return {
        "status": "success",
        "encoder_module": encoder.__module__,
        "encoder_signature": str(inspect.signature(encoder)),
        "encoder_source": inspect.getsource(encoder),
        "send_source": inspect.getsource(
            client_module.SteamClient.send
        )
  
    }

@app.get("/inspect-gc-routing")
async def inspect_gc_routing():
    import inspect
    import pysteam.client as client_module

    gc_class = client_module.CMsgGCClient
    header_class = client_module.CMsgProtoBufHeader

    return {
        "status": "success",
        "send_gc_source": inspect.getsource(
            client_module.SteamClient.send_gc
        ),
        "client_to_gc_emsg": (
            client_module.emsg.k_EMsgClientToGC
        ),
        "gc_message_module": gc_class.__module__,
        "gc_message_fields": [
            {
                "name": field.name,
                "number": field.number,
                "type": field.type
            }
            for field in gc_class.DESCRIPTOR.fields
        ],
        "header_module": header_class.__module__
    }

@app.get("/inspect-games-played")
async def inspect_games_played():
    import importlib
    import inspect

    results = {}

    modules = [
        "pysteam.proto.steammessages_clientserver_2_pb2",
        "pysteam.proto.enums_clientserver_pb2",
    ]

    for module_name in modules:
        try:
            module = importlib.import_module(module_name)

            matches = {}

            for name in dir(module):
                if any(term in name.lower() for term in [
                    "gamesplayed",
                    "appusage",
                    "engine"
                ]):
                    obj = getattr(module, name)

                    if hasattr(obj, "DESCRIPTOR"):
                        matches[name] = {
                            "fields": [
                                {
                                    "name": field.name,
                                    "number": field.number,
                                    "type": field.type
                                }
                                for field in obj.DESCRIPTOR.fields
                            ]
                        }

                    elif isinstance(obj, int):
                        matches[name] = obj

            results[module_name] = matches

        except Exception as exc:
            results[module_name] = {
                "error": str(exc)
            }

    return {
        "status": "success",
        "results": results
    }

@app.get("/inspect-decoder")
async def inspect_decoder():
    import inspect
    import pysteam.protocol as protocol

    results = {}

    for name in [
        "decode_packet",
        "peek_packet_type",
        "CMsgProtoBufHeader"
    ]:
        try:
            obj = getattr(protocol, name)

            if inspect.isclass(obj):
                results[name] = {
                    "fields": [
                        {
                            "name": field.name,
                            "number": field.number,
                            "type": field.type
                        }
                        for field in obj.DESCRIPTOR.fields
                    ]
                }
            else:
                results[name] = inspect.getsource(obj)

        except Exception as exc:
            results[name] = str(exc)

    return {
        "status": "success",
        "results": results
    }
@app.get("/inspect-routing-gc")
async def inspect_routing_gc():
    try:
        import pysteam.protocol as protocol

        header = protocol.CMsgProtoBufHeader

        field = header.DESCRIPTOR.fields_by_name.get("routing_gc")

        if field is None:
            return {
                "status": "success",
                "routing_gc": "not found"
            }

        return {
            "status": "success",
            "name": field.name,
            "number": field.number,
            "type": field.type,
            "message_type": (
                field.message_type.full_name
                if field.message_type else None
            )
        }

    except Exception as exc:
        return {
            "status": "error",
            "error": str(exc)
        }
