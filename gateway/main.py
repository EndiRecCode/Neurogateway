import os
import secrets
import time
from collections import deque
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi import Path as PathParam
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from .router import complete, registry, routes
from .schema import Character, Chat, Provider
from .store import Store


def error(status, message):
    return JSONResponse(
        {"error": {"message": message, "type": "gateway_error", "code": status}},
        status_code=status,
    )


@asynccontextmanager
async def lifespan(app):
    state = app.state
    state.admin, state.token, master = [
        os.environ[k] for k in ("NG_ADMIN", "NG_TOKEN", "NG_MASTER")
    ]
    keys = {state.admin, state.token, master}
    if len(keys) != 3 or any(
        len(k) < 32 or not k.isascii() or not k.isprintable() for k in keys
    ):
        raise RuntimeError("Run setup_env.py to generate distinct secrets")
    state.registry = registry()
    state.db = Store(os.getenv("NG_DB", "data/gateway.db"), master, state.registry)
    state.calls = deque()
    async with httpx.AsyncClient(
        timeout=httpx.Timeout(60, connect=6), trust_env=False
    ) as client:
        state.client = client
        yield


app = FastAPI(
    title="NeuroGateway",
    version="0.1.0",
    lifespan=lifespan,
    docs_url=None,
    redoc_url=None,
    openapi_url=None,
)


@app.exception_handler(HTTPException)
async def http_error(request, exc):
    return error(exc.status_code, exc.detail)


@app.exception_handler(RequestValidationError)
async def invalid(request, exc):
    return error(422, "Invalid request. Check field names, types and limits.")


@app.middleware("http")
async def protect(request: Request, call_next):
    path = request.url.path
    state = app.state
    if path.startswith(("/admin", "/v1")):
        auth = request.headers.get("authorization", "").encode()
        admin = secrets.compare_digest(auth, ("Bearer " + state.admin).encode())
        if not admin and (
            path.startswith("/admin")
            or not secrets.compare_digest(auth, ("Bearer " + state.token).encode())
        ):
            return error(401, "Invalid access token")
        if request.method in ("POST", "PUT"):
            if not request.headers.get("content-type", "").startswith(
                "application/json"
            ):
                return error(415, "Expected JSON")
            size = request.headers.get("content-length", "")
            if (
                not size.isascii()
                or not size.isdigit()
                or len(size) > 7
                or int(size) > 524288
            ):
                return error(413, "Send Content-Length up to 512 KiB")
        if path == "/v1/chat/completions":
            now = time.monotonic()
            while state.calls and state.calls[0] <= now - 60:
                state.calls.popleft()
            if len(state.calls) >= 120:
                return error(429, "Rate limit reached")
            state.calls.append(now)
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'"
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "no-store"
    return response


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/v1/models")
async def models():
    return dict(
        object="list",
        data=[
            dict(id=k, object="model", created=0, owned_by="neurogateway")
            for k in ["auto", *[p["name"] for p in routes(app.state.db)]]
        ],
    )


@app.post("/v1/chat/completions")
async def chat(body: Chat):
    return await complete(app, body)


@app.get("/admin/state")
async def dashboard(hours: int = Query(24, ge=1, le=168)):
    db = app.state.db
    return dict(
        providers=db.providers(), characters=db.characters(), stats=db.stats(hours)
    )


@app.put("/admin/providers/{name}")
async def configure(name: str, provider: Provider):
    if name not in app.state.registry:
        raise HTTPException(404, "Unknown provider")
    db = app.state.db
    key = db.secret(name) if provider.key is None else provider.key.get_secret_value()
    if key and (
        name == "ollama" or not key.isascii() or not key.isprintable() or " " in key
    ):
        raise HTTPException(422, "Invalid provider key")
    if provider.enabled and name != "ollama" and not key:
        raise HTTPException(422, "Add a provider key before enabling")
    db.save(name, provider)
    return {"ok": True}


@app.post("/admin/characters")
async def create(character: Character):
    return app.state.db.query(
        "INSERT INTO characters(config) VALUES(?) RETURNING id",
        character.model_dump_json(),
    )[0]


@app.put("/admin/characters/{cid}")
async def update(character: Character, cid: int = PathParam(gt=0, lt=2**63)):
    db = app.state.db
    if not db.query(
        "UPDATE characters SET config=? WHERE id=? RETURNING id",
        character.model_dump_json(),
        cid,
    ):
        raise HTTPException(404, "Unknown character")
    db.trim(cid, character.turns)
    return {"ok": True}


@app.delete("/admin/characters/{cid}/memory")
async def clear(cid: int = PathParam(gt=0, lt=2**63)):
    app.state.db.trim(cid, 0)
    return {"ok": True}


@app.delete("/admin/characters/{cid}")
async def delete(cid: int = PathParam(gt=0, lt=2**63)):
    app.state.db.query("DELETE FROM characters WHERE id=?", cid)
    await clear(cid)
    app.state.db.revisions.pop(cid, None)
    return {"ok": True}


if Path("web/dist").is_dir():
    app.mount("/", StaticFiles(directory="web/dist", html=True))
