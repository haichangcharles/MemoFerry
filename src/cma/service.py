"""Optional FastAPI service with server-bound scopes. No credentials in URLs."""

import hmac
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import Depends, FastAPI, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field

from .access import Access
from .client import Memory


class Payload(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Fact(Payload):
    text: str = Field(min_length=1, max_length=64000)
    key: str = Field(min_length=1, max_length=512)
    metadata: dict | None = None
    expected_revision: int | None = Field(default=None, ge=0)
    ttl: float | int | None = Field(default=None, gt=0)


class Question(Payload):
    query: str = Field(min_length=1, max_length=8192)
    key: str | None = None
    where: dict | None = None
    version: str = "current"
    limit: int = Field(default=5, ge=1, le=128)
    budget: int = Field(default=448, ge=1, le=448)


class Preview(Payload):
    plan: dict


class Apply(Preview):
    token: str = Field(min_length=64, max_length=64)


class Rating(Payload):
    rating: int = Field(ge=-1, le=1)


class AgentTurn(Payload):
    text: str = Field(min_length=1, max_length=64000)
    thread: str | None = None


class AgentApply(Apply):
    thread: str | None = None


def create_app(memory, grants, *, close=False, enable_planning=False):
    if type(enable_planning) is not bool:
        raise TypeError("enable_planning must be a boolean")
    if not grants or not all(
        isinstance(k, str)
        and len(k) >= 24
        and k.isascii()
        and not any(c.isspace() for c in k)
        and isinstance(v, Access)
        for k, v in grants.items()
    ):
        raise ValueError("Supply service grants keyed by long random bearer tokens")
    bound = tuple(grants.items())
    bearer = HTTPBearer(auto_error=False)

    def auth(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
        if credentials and credentials.credentials.isascii():
            for key, access in bound:
                if hmac.compare_digest(key, credentials.credentials):
                    return access
        raise HTTPException(
            401, "Authentication required", headers={"WWW-Authenticate": "Bearer"}
        )

    @asynccontextmanager
    async def lifespan(app):
        try:
            yield
        finally:
            if close:
                memory.close()

    app = FastAPI(
        title="OpenCMAmemory",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )

    @app.middleware("http")
    async def no_cache(request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        return response

    @app.exception_handler(PermissionError)
    async def denied(request, exc):
        return JSONResponse({"error": "Scope denied"}, status_code=403)

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return JSONResponse({"error": "Invalid request"}, status_code=422)

    @app.exception_handler(ValueError)
    async def conflict(request, exc):
        return JSONResponse(
            {"error": "Invalid input or stale state. Refresh and preview again."},
            status_code=409,
        )

    @app.get("/", response_class=HTMLResponse)
    def context_map():
        return HTMLResponse(
            Path(__file__).with_name("map.html").read_text(encoding="utf-8"),
            headers={
                "Content-Security-Policy": "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
                "Referrer-Policy": "no-referrer",
            },
        )

    @app.get("/health")
    def health():
        return {"ok": True}

    @app.get("/v1/threads")
    def threads(access: Access = Depends(auth)):
        return dict(threads=access.threads, write=access.write)

    @app.post("/v1/threads/{thread}/memories")
    def save(thread: str, body: Fact, access: Access = Depends(auth)):
        return memory.upsert(
            body.text,
            **body.model_dump(exclude={"text"}),
            **access.scope(thread, writing=True),
        )

    @app.post("/v1/threads/{thread}/search")
    def search(thread: str, body: Question, access: Access = Depends(auth)):
        result = memory.search(**body.model_dump(), **access.scope(thread))
        return dict(context=result["context"], trace=memory.explain())

    @app.get("/v1/threads/{thread}/map")
    def graph(thread: str, access: Access = Depends(auth)):
        return memory.graph(**access.scope(thread))

    @app.get("/v1/threads/{thread}/events")
    def events(thread: str, access: Access = Depends(auth)):
        return memory.events(**access.scope(thread))

    @app.post("/v1/threads/{thread}/feedback/{event_id}")
    def feedback(
        thread: str, event_id: str, body: Rating, access: Access = Depends(auth)
    ):
        return dict(
            id=memory.feedback(
                event_id, body.rating, **access.scope(thread, writing=True)
            )
        )

    @app.post("/v1/plans/preview")
    def preview(body: Preview, access: Access = Depends(auth)):
        return memory.preview_plan(body.plan, actor="human", **access.plan_scope())

    @app.post("/v1/plans/apply")
    def apply(body: Apply, access: Access = Depends(auth)):
        return memory.apply_plan(
            body.plan, token=body.token, actor="human", **access.plan_scope()
        )

    if enable_planning:

        @app.post("/v1/agent/plan")
        def propose(body: AgentTurn, access: Access = Depends(auth)):
            return memory.plan_turn(body.text, **access.plan_scope(body.thread))

        @app.post("/v1/agent/reflect/{thread}")
        def reflect(thread: str, access: Access = Depends(auth)):
            return memory.reflect(**access.scope(thread, writing=True))

        @app.post("/v1/agent/apply")
        def commit_agent(body: AgentApply, access: Access = Depends(auth)):
            return memory.apply_plan(
                body.plan,
                token=body.token,
                actor="agent",
                **access.plan_scope(body.thread),
            )

    return app


def from_env():
    path = Path(os.environ["OPENCMA_ACCESS_FILE"])
    entries = json.loads(path.read_text(encoding="utf-8"))
    grants = {k: Access(**v) for k, v in entries.items()}
    m = Memory(os.environ.get("OPENCMA_DB", "~/.cma/memory.sqlite3"), record_reads=True)
    try:
        return create_app(m, grants, close=True)
    except BaseException:
        m.close()
        raise


def main():
    import uvicorn

    uvicorn.run(
        from_env(),
        host=os.environ.get("OPENCMA_HOST", "127.0.0.1"),
        port=int(os.environ.get("OPENCMA_PORT", "8765")),
        access_log=False,
    )
