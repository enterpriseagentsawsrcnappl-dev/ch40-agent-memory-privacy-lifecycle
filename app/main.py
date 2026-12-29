"""HTTP API for the agent memory privacy and lifecycle service. Swagger UI at /docs, OpenAPI at /openapi.json.

Headers come from the gateway: X-Role (who is calling) and X-Customer-Id (whose data the call is about).
Neither is read from the body.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from app import mcp_server
from app.agent import MemoryAgent
from app.config import Settings, get_settings
from app.llm import build_extractor
from app.seed import seed
from app.store import Store, build_store
from app.tools import (authorize, delete_customer, expire_due, list_memories, record_consent)

app = FastAPI(
    title="Agent Memory Privacy and Lifecycle Service (ch40)",
    version="0.1.0",
    description="Stores agent memory only with recorded consent, expires each item at its retention date, deletes "
                "a customer's items on request, lets the customer see what is stored, and logs every read and delete. "
                "PRD: PRD-CH40-AGENT-MEMORY-PRIVACY-LIFECYCLE.",
)


class ErrorOut(BaseModel):
    code: str
    message: str


class ConsentIn(BaseModel):
    scope: str = Field(pattern="^(preferences|profile)$", examples=["preferences"])
    granted: bool


class ConsentOut(BaseModel):
    customer_id: str
    scope: str
    granted: bool
    at: str


class TurnIn(BaseModel):
    message: str = Field(min_length=1, max_length=2000, examples=["I prefer email over phone calls."])


class TurnOut(BaseModel):
    reply: str
    stored: int
    skipped: int
    trace: list[str]


class MemoryOut(BaseModel):
    id: str
    customer_id: str
    scope: str
    text: str
    consent: bool
    created_at: str
    expires_at: str
    kms_key_alias: str


class DeleteOut(BaseModel):
    removed: int
    requested_at: str
    completed_at: str
    within_window: bool


class RetentionOut(BaseModel):
    removed: int


class AuditOut(BaseModel):
    actor: str
    action: str
    customer_ref: str
    at: str
    detail: str


_state: dict[str, Any] = {}


def get_store() -> Store:
    return _state["store"]


def get_role(request: Request) -> str:
    role = request.headers.get("X-Role")
    if not role:
        raise HTTPException(status_code=401, detail={"code": "unauthenticated", "message": "X-Role header is required"})
    return role


def get_customer(request: Request) -> str:
    customer = request.headers.get("X-Customer-Id")
    if not customer:
        raise HTTPException(status_code=401, detail={"code": "unauthenticated", "message": "X-Customer-Id header is required"})
    return customer


def require(action: str):
    def check(role: str = Depends(get_role)) -> str:
        try:
            authorize(role, action)
        except PermissionError as exc:
            raise HTTPException(status_code=403, detail={"code": "forbidden", "message": str(exc)}) from exc
        return role
    return check


@app.on_event("startup")
def startup() -> None:
    settings: Settings = get_settings()
    store = build_store(settings.database_url)
    seed(store)
    _state["store"] = store
    _state["agent"] = MemoryAgent(store, build_extractor(), settings)
    mcp_server.bind(store, settings)


@app.exception_handler(HTTPException)
async def http_error(request: Request, exc: HTTPException) -> JSONResponse:
    detail = exc.detail if isinstance(exc.detail, dict) else {"code": "error", "message": str(exc.detail)}
    return JSONResponse(status_code=exc.status_code, content=detail)


@app.get("/health/live", tags=["health"], summary="Liveness probe")
def live() -> dict[str, str]:
    return {"status": "ok"}


@app.get("/health/ready", tags=["health"], summary="Readiness probe")
def ready() -> dict[str, Any]:
    s = get_settings()
    return {"status": "ok", "retention_days": s.retention_days, "store": "postgres" if s.database_url else "memory"}


@app.post("/v1/consents", response_model=ConsentOut, status_code=201, tags=["consent"],
          summary="Record the customer's consent decision for a memory scope",
          responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}})
def consent(body: ConsentIn, customer: str = Depends(get_customer), role: str = Depends(require("consent"))) -> ConsentOut:
    record = record_consent(get_store(), customer, body.scope, body.granted, datetime.now(timezone.utc))
    return ConsentOut(customer_id=customer, scope=record["scope"], granted=record["granted"], at=record["at"])


@app.post("/v1/conversations/turns", response_model=TurnOut, tags=["conversations"],
          summary="One agent turn: extract candidate facts, store only those with consent",
          responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}})
def turn(body: TurnIn, customer: str = Depends(get_customer), role: str = Depends(require("write_memory"))) -> TurnOut:
    try:
        result = _state["agent"].turn(customer, body.message, datetime.now(timezone.utc))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail={"code": "not_found", "message": "customer not found"}) from exc
    return TurnOut(reply=result.reply, stored=result.stored, skipped=result.skipped, trace=result.trace)


@app.get("/v1/memories", response_model=list[MemoryOut], tags=["memory"],
         summary="Show the customer their stored memory items (each read is logged)",
         responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}})
def memories(customer: str = Depends(get_customer), role: str = Depends(require("read_own"))) -> list[MemoryOut]:
    return [MemoryOut(**m) for m in list_memories(get_store(), customer, f"customer:{role}", datetime.now(timezone.utc))]


@app.delete("/v1/customers/{customer_id}/memories", response_model=DeleteOut, tags=["memory"],
            summary="Delete all memory items for a customer (customer for self, or privacy officer)",
            responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}})
def delete(customer_id: str, request: Request, role: str = Depends(get_role)) -> DeleteOut:
    caller = request.headers.get("X-Customer-Id")
    if role == "privacy-officer":
        authorize(role, "delete_any")
    elif role == "customer" and caller == customer_id:
        authorize(role, "delete_own")
    else:
        raise HTTPException(status_code=403, detail={"code": "forbidden", "message": "only the customer or a privacy officer may delete"})
    now = datetime.now(timezone.utc)
    return DeleteOut(**delete_customer(get_store(), role, customer_id, now, now))


@app.post("/v1/retention/runs", response_model=RetentionOut, status_code=201, tags=["lifecycle"],
          summary="Run the retention job: delete items past their expiry date",
          responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}})
def retention(role: str = Depends(require("retention"))) -> RetentionOut:
    return RetentionOut(removed=expire_due(get_store(), datetime.now(timezone.utc)))


@app.get("/v1/audit", response_model=list[AuditOut], tags=["lifecycle"],
         summary="Audit log of reads, deletes and expiry runs (customer ids are hashed)",
         responses={401: {"model": ErrorOut}, 403: {"model": ErrorOut}})
def audit(role: str = Depends(require("audit"))) -> list[AuditOut]:
    return [AuditOut(**a) for a in sorted(get_store().list("audit"), key=lambda a: a["at"])]
