"""One error shape for the whole API.

Why this file exists: a scientific tool must be able to say "I could not do
this, and here is exactly why" without the frontend having to guess. Every
failure the API can produce is one of the classes below, and every one of them
serialises to the same JSON envelope:

    {
      "error": {
        "code": "upstream_unavailable",
        "message": "KEGG did not respond after 3 attempts.",
        "detail": {"source": "kegg", "status": 503},
        "retryable": true
      }
    }

The frontend switches on `code`, shows `message`, and uses `retryable` to decide
whether to offer a retry button. This is what makes the honest-failure rule in
the development brief enforceable rather than aspirational: there is no code
path that returns a plausible-looking empty result instead of an error.
"""

from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException


class PlatformError(Exception):
    """Base class for every expected failure."""

    code: str = "internal_error"
    http_status: int = 500
    retryable: bool = False

    def __init__(self, message: str, detail: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.detail = detail or {}

    def to_payload(self) -> dict[str, Any]:
        return {
            "error": {
                "code": self.code,
                "message": self.message,
                "detail": self.detail,
                "retryable": self.retryable,
            }
        }


class InvalidInputError(PlatformError):
    """The user's input could not be used. Always explain what to change."""

    code = "invalid_input"
    http_status = 422


class NotFoundError(PlatformError):
    code = "not_found"
    http_status = 404


class UpstreamUnavailableError(PlatformError):
    """An external database could not be reached, or refused us.

    Retryable, because public APIs are busy rather than broken most of the time
    (PubChem returned PUGREST.ServerBusy during our very first test).
    """

    code = "upstream_unavailable"
    http_status = 503
    retryable = True


class UpstreamDataError(PlatformError):
    """An external database answered, but with something we cannot parse.

    Not retryable: asking again will return the same unparseable thing.
    """

    code = "upstream_data_error"
    http_status = 502


class DependencyMissingError(PlatformError):
    """A required local tool is not installed in this deployment.

    Used above all by the docking module: if AutoDock Vina is absent, the API
    says so plainly instead of inventing a score.
    """

    code = "dependency_missing"
    http_status = 501


class JobFailedError(PlatformError):
    code = "job_failed"
    http_status = 500


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(PlatformError)
    async def _platform_error(_: Request, exc: PlatformError) -> JSONResponse:
        return JSONResponse(status_code=exc.http_status, content=exc.to_payload())

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        # Translate FastAPI's own validation errors into the same envelope, so
        # the frontend never has to handle two different error shapes.
        err = InvalidInputError(
            "The request did not match the expected format.",
            {"fields": _summarise_validation(exc)},
        )
        return JSONResponse(status_code=err.http_status, content=err.to_payload())

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        """Catch the framework's own HTTP errors too.

        Without this, an unknown route returns Starlette's `{"detail": "Not
        Found"}`, which is a second error shape the frontend would have to
        understand. One envelope for every failure, with no exceptions, is the
        whole point of this module.
        """
        code = {
            401: "unauthorized",
            403: "forbidden",
            404: "not_found",
            405: "method_not_allowed",
        }.get(exc.status_code, "request_failed")

        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "code": code,
                    "message": str(exc.detail),
                    "detail": {},
                    "retryable": exc.status_code >= 500,
                }
            },
        )


def _summarise_validation(exc: RequestValidationError) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for e in exc.errors():
        location = ".".join(str(p) for p in e.get("loc", ()) if p != "body")
        out.append({"field": location or "body", "problem": e.get("msg", "invalid")})
    return out
