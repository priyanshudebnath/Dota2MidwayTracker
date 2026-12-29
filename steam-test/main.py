
import importlib
import inspect

from fastapi import FastAPI

app = FastAPI(
    title="Midway Steam Test",
    description="Isolated Steam SDK diagnostics"
)


@app.get("/")
def home():
    return {"status": "online"}


@app.get("/inspect-login-auto")
def inspect_login_auto():
    try:
        client_module = importlib.import_module("pysteam.client")
        auth_module = importlib.import_module("pysteam.accounts.auth")

        login_method = client_module.SteamClient.login_auto

        proto = getattr(auth_module, "auth_proto", None)

        guard_constants = {}

        if proto:
            for name in dir(proto):
                if name.startswith("k_EAuthSessionGuardType"):
                    guard_constants[name] = getattr(proto, name)

        return {
            "status": "success",
            "login_auto_signature": str(
                inspect.signature(login_method)
            ),
            "login_auto_source": inspect.getsource(login_method),
            "guard_constants": guard_constants
        }

    except Exception as exc:
        return {
            "status": "failed",
            "error_type": type(exc).__name__,
            "error": str(exc)
        }
