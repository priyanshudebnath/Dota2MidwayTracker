
import importlib
import inspect
import sys

from fastapi import FastAPI
from pysteam import SteamClient

app = FastAPI(
    title="Midway Steam Test",
    description="Isolated Steam SDK diagnostics"
)


@app.get("/")
def home():
    return {"status": "online", "service": "Midway Steam Test"}


@app.get("/inspect-auth")
async def inspect_auth():
    client = SteamClient()

    try:
        return {
            "status": "success",
            "client_methods": {
                name: str(inspect.signature(getattr(client, name)))
                for name in [
                    "login_auto", "login_saved", "logon",
                    "send_gc", "recv_gc", "aclose"
                ]
            },
            "auth_methods": {
                name: str(inspect.signature(getattr(client.auth, name)))
                for name in ["begin_credentials", "begin_qr"]
            }
        }
    finally:
        await client.aclose()


@app.get("/inspect-auth-models")
def inspect_auth_models():
    targets = [
        "pysteam.accounts.auth",
        "pysteam.accounts.credentials",
        "pysteam.accounts.guard",
        "pysteam.accounts.vault"
    ]

    results = {}

    for module_name in targets:
        try:
            module = importlib.import_module(module_name)
            classes = {}

            for name, obj in inspect.getmembers(module, inspect.isclass):
                if name in [
                    "LoginCredentials",
                    "LoginResult",
                    "GuardChallenge",
                    "EncryptedFileCredentialStore",
                    "CredentialStore"
                ]:
                    try:
                        signature = str(inspect.signature(obj))
                    except Exception:
                        signature = "Unavailable"

                    classes[name] = {
                        "module": obj.__module__,
                        "signature": signature,
                        "annotations": getattr(obj, "__annotations__", {})
                    }

            results[module_name] = classes

        except Exception as exc:
            results[module_name] = {
                "error": str(exc)
            }

    return {
        "status": "success",
        "models": results
    }
