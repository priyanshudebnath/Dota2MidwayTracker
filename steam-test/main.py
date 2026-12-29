
import inspect
import importlib

from fastapi import FastAPI

app = FastAPI(
    title="Midway Steam Test",
    description="Isolated Steam SDK diagnostics"
)


@app.get("/")
def home():
    return {"status": "online"}


@app.get("/inspect-login-internals")
def inspect_login_internals():
    try:
        module = importlib.import_module("pysteam.client")
        client_class = module.SteamClient

        methods = [
            "_login_auto",
            "login_auto"
        ]

        sources = {}

        for name in methods:
            method = getattr(client_class, name, None)

            if method is not None:
                try:
                    sources[name] = inspect.getsource(method)
                except Exception as exc:
                    sources[name] = str(exc)

        handler = getattr(module, "GuardChallengeHandler", None)

        return {
            "status": "success",
            "login_methods": sources,
            "challenge_handler": str(handler),
            "handler_module": getattr(handler, "__module__", None),
            "handler_annotations": getattr(handler, "__annotations__", {})
        }

    except Exception as exc:
        return {
            "status": "failed",
            "error_type": type(exc).__name__,
            "error": str(exc)
        }
