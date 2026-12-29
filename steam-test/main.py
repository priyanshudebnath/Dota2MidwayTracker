
import importlib
import importlib.metadata
import inspect
import pkgutil
import sys

from fastapi import FastAPI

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
        client_class = getattr(package, "SteamClient", None)

        if client_class is None:
            return {
                "status": "failed",
                "error": "SteamClient class not found"
            }

        relevant_methods = [
            name for name in dir(client_class)
            if not name.startswith("_")
            and any(word in name.lower() for word in [
                "login", "auth", "gc", "connect",
                "close", "disconnect", "guard",
                "account", "logout"
            ])
        ]

        try:
            constructor = str(inspect.signature(client_class))
        except Exception:
            constructor = "Unavailable"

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
            "client_class": str(client_class),
            "constructor": constructor,
            "relevant_methods": relevant_methods,
            "modules": modules
        }

    except Exception as exc:
        return {
            "status": "failed",
            "error_type": type(exc).__name__,
            "error": str(exc)
        }
