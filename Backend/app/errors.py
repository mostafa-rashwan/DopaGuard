"""Error format of file 03: { "error": { "code", "message", "fields" } }."""
import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import IntegrityError
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger("dopaguard")


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, fields: dict | None = None):
        self.status, self.code, self.message, self.fields = status, code, message, fields or {}


def _body(code: str, message: str, fields: dict | None = None) -> dict:
    return {"error": {"code": code, "message": message, "fields": fields or {}}}


def install(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api(_: Request, e: ApiError):
        return JSONResponse(_body(e.code, e.message, e.fields), status_code=e.status)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, e: RequestValidationError):
        fields: dict[str, list[str]] = {}
        for err in e.errors():
            key = ".".join(str(p) for p in err["loc"] if p not in ("body", "query"))
            fields.setdefault(key or "body", []).append(err["msg"])
        return JSONResponse(_body("validation_error", "Some fields are invalid", fields), status_code=422)

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, e: StarletteHTTPException):
        code = {404: "not_found", 401: "unknown_device", 405: "method_not_allowed"}.get(e.status_code, "error")
        return JSONResponse(_body(code, str(e.detail)), status_code=e.status_code)

    @app.exception_handler(IntegrityError)
    async def _conflict(_: Request, e: IntegrityError):
        """Another request changed the same rows first. Sending it again works, and the phone does."""
        log.warning("Conflicting write: %s", e.orig)
        return JSONResponse(_body("conflict", "The data changed meanwhile, try again"), status_code=409)

    @app.exception_handler(Exception)
    async def _crash(_: Request, __: Exception):
        # No logging here: Starlette raises the error again after this response and uvicorn logs it.
        return JSONResponse(_body("server_error", "Something went wrong on the server"), status_code=500)
