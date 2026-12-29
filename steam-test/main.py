
import os
import importlib.metadata
from fastapi import FastAPI

app = FastAPI(
    title="Midway Steam Test",
    description="Isolated Steam SDK compatibility test"
)


@app.get("/")
def home():
    return {
        "status": "online",
        "service": "Midway Steam Test"
    }


@app.get("/test-sdk")
def test_sdk():
    try:
        version = importlib.metadata.version("pysteam-sdk")

        return {
            "status": "success",
            "package": "pysteam-sdk",
            "version": version,
            "python_version": os.sys.version
        }

    except Exception as exc:
        return {
            "status": "failed",
            "error": str(exc)
        }
