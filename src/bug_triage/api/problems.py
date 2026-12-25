"""Every error answer has one shape: application/problem+json (RFC 9457)."""

import logging
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from starlette.exceptions import HTTPException

from bug_triage.triage import errors

logger = logging.getLogger("bug_triage")

PROBLEM_JSON = "application/problem+json"


class Problem(BaseModel):
    type: str
    title: str
    status: int
    detail: str


class FieldError(BaseModel):
    field: str
    message: str


class ValidationProblem(Problem):
    errors: list[FieldError]


# Error class -> status, type and title.
TRIAGE_PROBLEMS: dict[type[errors.TriageError], tuple[int, str, str]] = {
    errors.TriageNotFound: (404, "not-found", "Not found"),
    errors.StaleVersion: (409, "stale-version", "This triage changed"),
    errors.NotReviewable: (409, "not-reviewable", "This triage is not awaiting review"),
    errors.NotRetryable: (409, "not-retryable", "This triage cannot be retried"),
    errors.ActionNotFound: (404, "not-found", "Not found"),
    errors.StaleAction: (409, "stale-version", "This action changed"),
    errors.NotDecidable: (409, "not-decidable", "This action is not waiting"),
    errors.TicketNotReady: (409, "ticket-not-ready", "The ticket is not done yet"),
    errors.ActionNotRetryable: (409, "not-retryable", "This action cannot be retried"),
    errors.IdempotencyKeyReused: (
        422,
        "idempotency-key-reused",
        "This Idempotency-Key was already used",
    ),
    errors.TooBusy: (503, "too-busy", "Too many triages are waiting"),
}

# Errors that come from the web framework itself.
HTTP_PROBLEMS: dict[int, tuple[str, str, str]] = {
    404: ("not-found", "Not found", "There is nothing at this address."),
    405: ("method-not-allowed", "Method not allowed", "This address does not support that method."),
    413: ("too-large", "The request is too large", "Send a shorter report."),
}


def problem_response(
    status: int,
    type_name: str,
    title: str,
    detail: str,
    headers: dict[str, str] | None = None,
    **extra: Any,
) -> JSONResponse:
    body = {
        "type": f"/problems/{type_name}",
        "title": title,
        "status": status,
        "detail": detail,
        **extra,
    }
    return JSONResponse(body, status, headers=headers, media_type=PROBLEM_JSON)


def validation_response(field_errors: list[dict[str, str]]) -> JSONResponse:
    detail = "; ".join(f"{item['field']}: {item['message']}" for item in field_errors)
    return problem_response(
        422, "validation", "The request is not valid", detail, errors=field_errors
    )


def add_problem_handlers(app: FastAPI) -> None:
    @app.exception_handler(errors.TriageError)
    def triage_error(request: Request, error: errors.TriageError) -> JSONResponse:
        status, type_name, title = TRIAGE_PROBLEMS[type(error)]
        headers = {"Retry-After": "30"} if status == 503 else None
        return problem_response(status, type_name, title, str(error), headers)

    @app.exception_handler(errors.InvalidInput)
    def invalid_input(request: Request, error: errors.InvalidInput) -> JSONResponse:
        return validation_response([{"field": error.field, "message": str(error)}])

    @app.exception_handler(RequestValidationError)
    def invalid_request(request: Request, error: RequestValidationError) -> JSONResponse:
        return validation_response(
            [
                {"field": _field_name(item["loc"]), "message": _message(item)}
                for item in error.errors()
            ]
        )

    @app.exception_handler(HTTPException)
    def http_error(request: Request, error: HTTPException) -> JSONResponse:
        if error.status_code == 400:  # FastAPI could not decode the body
            return validation_response(
                [{"field": "body", "message": "The body is not valid JSON."}]
            )
        type_name, title, detail = HTTP_PROBLEMS.get(
            error.status_code, ("http-error", "Request failed", str(error.detail))
        )
        return problem_response(
            error.status_code, type_name, title, detail, dict(error.headers or {})
        )

    @app.exception_handler(Exception)
    def unexpected_error(request: Request, error: Exception) -> JSONResponse:
        return problem_response(
            500,
            "internal",
            "Something went wrong",
            "The server hit an unexpected error. Try again, or check the server log.",
        )


def _field_name(location: tuple[int | str, ...]) -> str:
    """("body", "corrections", "team") becomes "corrections.team"."""
    source, *path = location
    # A body that is not JSON at all has a position here instead of a name.
    if not path or (source == "body" and isinstance(path[0], int)):
        return str(source)
    return ".".join(str(part) for part in path)


def _message(item: dict[str, Any]) -> str:
    return item["msg"].removeprefix("Value error, ")


def problem_docs(*statuses: int) -> dict[int | str, dict[str, Any]]:
    """The `responses` argument that documents these errors on a route."""
    descriptions = {
        404: "Nothing has this id",
        409: "It changed, or is not in the right state",
        413: "The request body is too large",
        422: "The request is not valid",
        500: "Unexpected error",
        503: "Too many triages are waiting to run",
    }
    return {
        status: {
            "description": descriptions[status],
            "content": {
                PROBLEM_JSON: {
                    "schema": {
                        "$ref": "#/components/schemas/"
                        + ("ValidationProblem" if status == 422 else "Problem")
                    }
                }
            },
        }
        for status in statuses
    }


def add_problem_schemas(app: FastAPI) -> None:
    """FastAPI only lists schemas of JSON bodies, so add the problem ones."""
    build_openapi = app.openapi

    def openapi() -> dict[str, Any]:
        document = build_openapi()
        schemas = document.setdefault("components", {}).setdefault("schemas", {})
        for model in (Problem, ValidationProblem, FieldError):
            schema = model.model_json_schema(ref_template="#/components/schemas/{model}")
            schema.pop("$defs", None)
            schemas[model.__name__] = schema
        return document

    app.openapi = openapi
