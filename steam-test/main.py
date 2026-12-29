
import importlib
import inspect

from fastapi import FastAPI
from pysteam import SteamClient

app = FastAPI(
    title="Midway Steam Test",
    description="Isolated Steam SDK diagnostics"
)


@app.get("/")
def home():
    return {
        "status": "online",
        "service": "Midway Steam Test"
    }


@app.get("/inspect-session")
def inspect_session():
    module = importlib.import_module("pysteam.accounts.auth")

    class_names = [
        "AuthSession",
        "AuthTokens",
        "GuardChallenge",
        "LoginResult"
    ]

    results = {}

    for class_name in class_names:
        cls = getattr(module, class_name, None)

        if cls is None:
            results[class_name] = "Not found in this module"
            continue

        methods = {}

        for name, member in inspect.getmembers(cls):
            if name.startswith("_"):
                continue

            if callable(member):
                try:
                    methods[name] = str(inspect.signature(member))
                except Exception:
                    methods[name] = "Signature unavailable"

        results[class_name] = {
            "module": cls.__module__,
            "annotations": getattr(cls, "__annotations__", {}),
            "methods": methods
        }

    return {
        "status": "success",
        "classes": results
    }


@app.get("/inspect-auth")
async def inspect_auth():
    client = SteamClient()

    try:
        return {
            "status": "success",
            "login_auto": str(
                inspect.signature(client.login_auto)
            ),
            "begin_credentials": str(
                inspect.signature(client.auth.begin_credentials)
            )
        }
    finally:
        await client.aclose()
