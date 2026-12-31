"""HTTP adapter for the public-key directory and message relay."""

import uvicorn
from fastapi import FastAPI, Request, Response
from fastapi.responses import JSONResponse

from nso_contracts.models import Envelope, PreKeyBundle, Registration, UserId
from nso_server.relay import Relay, RelayError


def create_app(relay: Relay | None = None) -> FastAPI:
    """Compose a fresh in-memory relay, or inject one for tests."""
    store = relay if relay is not None else Relay()
    app = FastAPI(title="NSO relay", version="0.1.0")

    @app.exception_handler(RelayError)
    async def relay_error(_request: Request, error: RelayError) -> JSONResponse:
        return JSONResponse(status_code=error.status_code, content={"detail": str(error)})

    @app.get("/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/devices", status_code=201)
    def register(registration: Registration) -> Response:
        store.register(registration)
        return Response(status_code=201)

    @app.post("/devices/{user}/bundle")
    def bundle(user: UserId) -> PreKeyBundle:
        return store.fetch_bundle(user)

    @app.post("/messages", status_code=202)
    def submit(envelope: Envelope) -> Response:
        store.submit(envelope)
        return Response(status_code=202)

    @app.post("/devices/{user}/inbox")
    def poll(user: UserId) -> tuple[Envelope, ...]:
        return store.poll(user)

    return app


app = create_app()


def main() -> None:
    """Run the development relay on loopback."""
    uvicorn.run(app, host="127.0.0.1", port=8000)
