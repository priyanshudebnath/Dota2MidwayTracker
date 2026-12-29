
import importlib
import importlib.metadata
import inspect
import pkgutil
import sys

from fastapi import FastAPI
from pysteam import SteamClient

app = FastAPI(
    title="Midway Steam Test",
    description="Isolated Steam SDK diagnostics"
)


def get_signature(obj, name):
    try:
        method = getattr(obj, name)
        return str(inspect.signature(method))
    except Exception as exc:
        return f"Unavailable: {exc}"


@app.get("/")
def home():
    return {
        "status": "online",
        "service": "Midway Steam Test"
    }


@app.get("/test-sdk")
def test_sdk():
    return {
        "status": "success",
        "package": "pysteam-sdk",
        "version": importlib.metadata.version("pysteam-sdk"),
        "python_version": sys.version
    }


@app.get("/inspect-sdk")
def inspect_sdk():
    try:
        package = importlib.import_module("pysteam")

        modules = sorted(
            module.name
            for module in pkgutil.walk_packages(
                package.__path__,
                package.__name__ + "."
            )
        )

        return {
            "status": "success",
            "package": "pysteam",
            "client_class": str(SteamClient),
            "constructor": str(inspect.signature(SteamClient)),
            "modules": modules
        }

    except Exception as exc:
        return {
            "status": "failed",
            "error": str(exc)
        }


@app.get("/inspect-auth")
async def inspect_auth():
    client = SteamClient()

    try:
        auth = client.auth

        client_methods = [
            "connect",
            "login_auto",
            "login_saved",
            "login_anonymous",
            "logon",
            "send_gc",
            "recv_gc",
            "aclose"
        ]

        auth_methods = [
            "begin_credentials",
            "begin_qr"
        ]

        return {
            "status": "success",
            "client_type": str(type(client)),
            "auth_type": str(type(auth)),
            "client_methods": {
                name: get_signature(client, name)
                for name in client_methods
            },
            "auth_methods": {
                name: get_signature(auth, name)
                for name in auth_methods
            }
        }

    except Exception as exc:
        return {
            "status": "failed",
            "error_type": type(exc).__name__,
            "error": str(exc)
        }

    finally:
        await client.aclose()
