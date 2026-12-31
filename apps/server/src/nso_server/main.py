"""Relay server entry point; no message handling is implemented yet."""

import uvicorn
from fastapi import FastAPI

app = FastAPI(title="NSO relay", version="0.1.0")


@app.get("/health")
def health() -> dict[str, str]:
    """Return the relay process health."""
    return {"status": "ok"}


def main() -> None:
    """Run the development relay."""
    uvicorn.run(app, host="127.0.0.1", port=8000)
