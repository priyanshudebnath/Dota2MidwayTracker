
import inspect
import typing
from fastapi import FastAPI
from pysteam import SteamClient
from pysteam.accounts import auth

app = FastAPI(
    title="Midway Steam Test",
    description="Isolated Steam SDK diagnostics"
)


@app.get("/")
def home():
    return {"status": "online"}


@app.get("/inspect-login-flow")
def inspect_login_flow():
    results = {}

    targets = {
        "login_auto": SteamClient.login_auto,
        "begin_credentials": auth.AuthenticationClient.begin_credentials,
        "submit_guard_code": auth.AuthSession.submit_guard_code,
        "wait_for_tokens": auth.AuthSession.wait_for_tokens,
        "poll": auth.AuthSession.poll
    }

    for name, method in targets.items():
        try:
            results[name] = {
                "signature": str(inspect.signature(method)),
                "annotations": {
                    key: str(value)
                    for key, value in typing.get_type_hints(method).items()
                },
                "source": inspect.getsource(method)[:12000]
            }
        except Exception as exc:
            results[name] = {
                "error": str(exc)
            }

    return {
        "status": "success",
        "methods": results
    }
