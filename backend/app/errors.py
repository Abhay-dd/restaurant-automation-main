"""Error responses and error logging.

Every failed API call is logged as one line on the server console (and so in Render's Logs tab):
    API 401 POST /api/v1/auth/login -> INVALID_CREDENTIALS: Incorrect login details
4xx are warnings, 5xx are errors; an unexpected crash also logs its full traceback. Request bodies, query
strings, cookies and headers are never logged, so passwords and session tokens stay out of the logs.
"""
import logging
import time

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

log = logging.getLogger("uvicorn.error")  # configured by uvicorn: shows in the console and in Render logs


def log_api_error(request: Request, status: int, code: str, message: str, details=None) -> None:
    started = getattr(request.state, "started_at", None)
    took = f" ({(time.perf_counter() - started) * 1000:.0f} ms)" if started else ""
    fields = f" [{'; '.join(f'{d["field"]}: {d["message"]}' for d in details)}]" if details else ""
    log.log(logging.ERROR if status >= 500 else logging.WARNING, "API %s %s %s -> %s: %s%s%s",
            status, request.method, request.url.path, code, message, fields, took)


class AppError(Exception):
    def __init__(self, status_code: int, code: str, message: str):
        self.status_code = status_code
        self.code = code
        self.message = message


def not_found(what: str = "Resource") -> AppError:
    return AppError(404, "NOT_FOUND", f"{what} not found")


def _body(code: str, message: str, details=None) -> dict:
    error = {"code": code, "message": message}
    if details:
        error["details"] = details
    return {"error": error}


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(request: Request, exc: AppError):
        log_api_error(request, exc.status_code, exc.code, exc.message)
        return JSONResponse(status_code=exc.status_code, content=_body(exc.code, exc.message))

    @app.exception_handler(RequestValidationError)
    async def _validation(request: Request, exc: RequestValidationError):
        details = [
            {"field": ".".join(str(p) for p in e["loc"][1:]), "message": e["msg"]} for e in exc.errors()
        ]  # field names and messages only: the submitted values (e.g. a password) are never echoed or logged
        log_api_error(request, 422, "VALIDATION_ERROR", "Invalid request", details)
        return JSONResponse(status_code=422, content=_body("VALIDATION_ERROR", "Invalid request", details))

    @app.exception_handler(StarletteHTTPException)
    async def _http(request: Request, exc: StarletteHTTPException):
        if exc.status_code == 404 and exc.detail == "Not Found":
            # No such route (not a missing record): usually a backend started before the code was updated.
            message = "The server does not have this feature. If the code was just updated, restart the backend."
            log_api_error(request, 404, "ROUTE_NOT_FOUND", message)
            return JSONResponse(status_code=404, content=_body("ROUTE_NOT_FOUND", message))
        code = {404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED"}.get(exc.status_code, "HTTP_ERROR")
        log_api_error(request, exc.status_code, code, str(exc.detail))
        return JSONResponse(status_code=exc.status_code, content=_body(code, str(exc.detail)))


def register_crash_logging(app: FastAPI) -> None:
    """Outermost middleware: times each request, and turns an unexpected exception into one logged traceback
    (with method and path) plus a JSON 500, instead of a bare "Internal Server Error"."""
    @app.middleware("http")
    async def _crash_log(request: Request, call_next):
        request.state.started_at = time.perf_counter()
        try:
            return await call_next(request)
        except Exception:
            log.exception("API 500 %s %s -> INTERNAL_ERROR (unexpected crash, traceback below)",
                          request.method, request.url.path)
            return JSONResponse(status_code=500, content=_body(
                "INTERNAL_ERROR", "Something went wrong on the server. It has been logged."))
