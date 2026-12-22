import logging
import threading
from contextlib import asynccontextmanager, contextmanager
from uuid import uuid4

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from langgraph.types import Command

from api.frontend import mount_frontend
from api.schema.triage import (
    BugTriageRequest,
    ReviewTriageRequest,
    RunProblem,
    TriageThreadResponse,
)
from graph.graph import checkpointer, graph
from Models.Nodes import llm_cache

logger = logging.getLogger("bug_triage")

# Threads with a run in progress. The checkpoint alone cannot tell a running
# graph from one that stopped halfway, so this process keeps track itself.
_running: set[str] = set()
_running_lock = threading.Lock()


class TriageNotReady(Exception):
    """The triage is running or failed, so there is no result to act on."""

    def __init__(self, thread_id: str, status: str, detail: str, status_code: int = 409):
        self.status_code = status_code
        self.problem = RunProblem(thread_id=thread_id, status=status, detail=detail)


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    if llm_cache is not None:
        llm_cache.close()
    checkpointer.conn.close()


app = FastAPI(title="Bug Triage API", lifespan=lifespan)


@app.exception_handler(TriageNotReady)
def triage_not_ready(request: Request, error: TriageNotReady):
    return JSONResponse(error.problem.model_dump(), status_code=error.status_code)


@app.get("/healthz", include_in_schema=False)
def healthz():
    return {"status": "ok"}


def _thread_config(thread_id: str) -> dict:
    return {
        "configurable": {
            "thread_id": thread_id
        }
    }


def _is_running(thread_id: str) -> bool:
    with _running_lock:
        return thread_id in _running


def _still_running(thread_id: str) -> TriageNotReady:
    return TriageNotReady(
        thread_id, "running", "This triage is still running. Try again shortly."
    )


def _failed(thread_id: str, status_code: int = 409) -> TriageNotReady:
    return TriageNotReady(
        thread_id,
        "failed",
        "The last run failed, so there is nothing to review yet. "
        f"Run it again with POST /bug-triage/{thread_id}/retry.",
        status_code,
    )


@contextmanager
def _claim(thread_id: str):
    """Let only one request at a time change a triage."""
    with _running_lock:
        if thread_id in _running:
            raise _still_running(thread_id)
        _running.add(thread_id)
    try:
        yield
    finally:
        with _running_lock:
            _running.discard(thread_id)


def _saved_snapshot(thread_id: str):
    snapshot = graph.get_state(_thread_config(thread_id))
    if not snapshot.values:
        raise HTTPException(
            status_code=404,
            detail=f"Unknown thread_id: {thread_id}",
        )
    return snapshot


def _is_unfinished(snapshot) -> bool:
    """True if the graph stopped somewhere other than the human review."""
    return bool(snapshot.next) and snapshot.next != ("human_review",)


def _run_graph(thread_id: str, graph_input) -> None:
    """Run until the next pause. The caller must hold the claim.

    An input of None continues from the last saved step.
    """
    try:
        graph.invoke(graph_input, config=_thread_config(thread_id))
    except Exception as error:
        logger.exception("Triage %s failed", thread_id)
        raise _failed(thread_id, status_code=500) from error


def _thread_response(thread_id: str) -> TriageThreadResponse:
    # Checked before and after reading, so a run that starts or ends in
    # between is never mistaken for a failed one.
    was_running = _is_running(thread_id)
    snapshot = _saved_snapshot(thread_id)
    if was_running or _is_running(thread_id):
        raise _still_running(thread_id)
    if _is_unfinished(snapshot):
        raise _failed(thread_id)

    values = snapshot.values
    human_decision = values.get("human_decision")
    if snapshot.next:
        status = "awaiting_review"
    elif human_decision and human_decision.decision == "reject":
        status = "rejected"
    else:
        status = "completed"

    return TriageThreadResponse(
        thread_id=thread_id,
        status=status,
        bug_report=values["bug_report"],
        triage_result=values["triage_result"],
        evaluation=values["evaluation"],
        revision_count=values.get("revision_count", 0),
        review_round=values.get("review_round", 1),
        human_decision=human_decision,
        review_history=values.get("review_history", []),
    )


RUN_PROBLEMS = {
    409: {"model": RunProblem, "description": "The triage is running or failed"},
    500: {"model": RunProblem, "description": "The run failed"},
}


@app.post(
    "/bug-triage",
    response_model=TriageThreadResponse,
    responses={500: RUN_PROBLEMS[500]},
)
def create_bug_triage(request: BugTriageRequest):
    bug = request.bug_report

    if not bug.strip():
        raise HTTPException(status_code=422, detail="Bug report is empty.")

    thread_id = str(uuid4())

    initial_state = {
        "raw_bug": bug,
        "worker_results": [],
        "revision_count": 0,
        "review_round": 1,
        "review_history": [],
    }
    with _claim(thread_id):
        _run_graph(thread_id, initial_state)

    return _thread_response(thread_id)


@app.get(
    "/bug-triage/{thread_id}",
    response_model=TriageThreadResponse,
    responses={409: RUN_PROBLEMS[409]},
)
def get_bug_triage(thread_id: str):
    return _thread_response(thread_id)


@app.post(
    "/bug-triage/{thread_id}/retry",
    response_model=TriageThreadResponse,
    responses=RUN_PROBLEMS,
)
def retry_bug_triage(thread_id: str):
    """Continue a failed run from its last finished step."""
    with _claim(thread_id):
        if not _is_unfinished(_saved_snapshot(thread_id)):
            raise HTTPException(
                status_code=409,
                detail="Only a failed triage can be retried.",
            )
        _run_graph(thread_id, None)
    return _thread_response(thread_id)


@app.post(
    "/bug-review",
    response_model=TriageThreadResponse,
    responses=RUN_PROBLEMS,
)
def review_request(request: ReviewTriageRequest):
    thread_id = request.thread_id

    # The state is read inside the claim, so it cannot change before the
    # decision is applied.
    with _claim(thread_id):
        snapshot = _saved_snapshot(thread_id)
        if _is_unfinished(snapshot):
            raise _failed(thread_id)
        if not snapshot.next:
            raise HTTPException(
                status_code=409,
                detail="This triage is not awaiting review.",
            )
        _run_graph(
            thread_id,
            Command(resume={
                "decision": request.decision,
                "feedback": request.feedback,
            }),
        )
    return _thread_response(thread_id)


# Registered last so the API routes above take precedence over "/".
mount_frontend(app)
