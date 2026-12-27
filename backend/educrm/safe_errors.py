"""Error replies that never repeat what the caller sent. FastAPI's defaults echo the input back."""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


def install(app: FastAPI) -> None:
    @app.exception_handler(RequestValidationError)
    def invalid(_: Request, error: RequestValidationError) -> JSONResponse:
        fields = sorted({str(e["loc"][-1]) for e in error.errors() if e["type"] != "extra_forbidden" and len(e["loc"]) > 1})
        return JSONResponse({"detail": "Check these fields: " + ", ".join(fields) if fields else "That request is not valid."}, 422)
