"""Optional scoped REST gateway. Only host-created handles can receive requests."""

import hmac

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field

from .backends import WriteUnconfirmed
from .router import BoundRouter, _transient


class Selection(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    engine: str | None = Field(default=None, max_length=127)


class Outcome(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    receipt: str = Field(min_length=32, max_length=32)
    helpful: bool


class Add(Selection):
    text: str = Field(min_length=1, max_length=64000)


class Question(Selection):
    query: str = Field(min_length=1, max_length=8192)


class Search(Question):
    expected_default: str | None = Field(default=None, max_length=127)
    where: dict | None = None
    limit: int = Field(default=5, ge=1, le=128)
    fallback: list[str] = Field(default_factory=list, max_length=3)


class ListPage(Selection):
    where: dict | None = None
    limit: int = Field(default=64, ge=1, le=128)


def create_gateway(grants, *, marketplace=None, console="router.html"):
    """Bind independent bearer tokens to pre-authorized users, threads and engines."""
    if (
        not isinstance(grants, dict)
        or not grants
        or not all(
            isinstance(k, str)
            and k.isascii()
            and k.isprintable()
            and " " not in k
            and len(k) >= 24
            and isinstance(v, BoundRouter)
            for k, v in grants.items()
        )
    ):
        raise ValueError("Use long random credentials bound to scoped router handles")
    if console not in ("router.html", "studio.html"):
        raise ValueError("Unknown console")
    bound = tuple(grants.items())
    bearer = HTTPBearer(auto_error=False)
    app = FastAPI(title="OpenCMAmemory", version="1", docs_url=None, redoc_url=None)

    def grant(
        credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
        x_opencma_scope: str | None = Header(default=None),
    ):
        if credentials and credentials.credentials.isascii():
            for token, handle in bound:
                if hmac.compare_digest(token, credentials.credentials):
                    if (
                        x_opencma_scope is not None
                        and x_opencma_scope != handle.catalog()["binding"]
                    ):
                        raise HTTPException(403, "Scope mismatch")
                    return handle
        raise HTTPException(
            401, "Authentication required", headers={"WWW-Authenticate": "Bearer"}
        )

    @app.middleware("http")
    async def no_cache(request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return JSONResponse({"error": "Invalid request"}, status_code=422)

    def invoke(method, body):
        try:
            request = body.model_dump()
            if isinstance(body, Search) and body.expected_default is None:
                request.pop("expected_default")
            return method(**request)
        except WriteUnconfirmed as exc:
            return JSONResponse(
                {
                    "error": "write_unconfirmed",
                    "provider": exc.provider,
                    "session_id": exc.session_id,
                },
                status_code=502,
            )
        except PermissionError:
            raise HTTPException(403, "Route or operation denied") from None
        except ValueError:
            raise HTTPException(422, "Invalid request or provider result") from None
        except Exception as exc:
            raise HTTPException(
                503 if _transient(exc) else 502,
                "Provider failed. Check the original operation before retrying.",
            ) from None

    @app.get("/", response_class=HTMLResponse, include_in_schema=False)
    def show_console():
        import base64
        import hashlib
        from importlib.resources import files

        html = files("cma").joinpath(console).read_text(encoding="utf-8")
        script = html.split("<script>", 1)[1].split("</script>", 1)[0]
        sha = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode()
        return HTMLResponse(
            html,
            headers={
                "Content-Security-Policy": f"default-src 'none'; script-src 'sha256-{sha}'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
            },
        )

    @app.get("/v1/engines")
    def catalog(m=Depends(grant)):
        data = m.catalog()
        if marketplace is not None:
            data["marketplace"] = True
        return data

    @app.get("/v1/usage")
    def usage(m=Depends(grant)):
        return m.usage()

    @app.post("/v1/feedback")
    def feedback(body: Outcome, m=Depends(grant)):
        return invoke(m.feedback, body)

    @app.post("/v1/search")
    def search(body: Search, m=Depends(grant)):
        return invoke(m.search, body)

    @app.post("/v1/memories")
    def add(body: Add, m=Depends(grant)):
        return invoke(m.add, body)

    @app.post("/v1/list")
    def get_all(body: ListPage, m=Depends(grant)):
        return invoke(m.get_all, body)

    @app.post("/v1/answer")
    def answer(body: Question, m=Depends(grant)):
        return invoke(m.answer, body)

    if marketplace is not None:
        from fastapi.responses import Response

        @app.get("/v1/marketplace")
        def browse(q: str = "", m=Depends(grant)):
            return {"packages": marketplace.search(q)}

        @app.get("/v1/marketplace/{digest}")
        def download(digest: str, m=Depends(grant)):
            try:
                info, raw = marketplace.fetch(digest)
            except ValueError:
                raise HTTPException(404, "No such package") from None
            return Response(
                raw,
                media_type="application/octet-stream",
                headers={"X-Wheel-Name": info["filename"]},
            )

    return app
