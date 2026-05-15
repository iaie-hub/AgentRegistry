"""Agent REST API routes.

Thin HTTP layer: validates requests, delegates to core services, maps
service exceptions to HTTP error responses.

Endpoints:
- POST /agents/register        → AgentService.register
- POST /agents/heartbeat       → AgentService.heartbeat
- POST /agents/deregister      → AgentService.deregister
- GET  /agents                 → AgentService.discover
- GET  /agents/{agent_id}      → AgentService.get
- PATCH /agents/{agent_id}/permissions → AgentService.update_permissions
- POST /messages/send          → MessageService.send

Collaboration (read-only, direct storage access — no MQ round-trip):
- GET  /discussions            → list all active discussions
- GET  /discussions/{id}       → get a single discussion with participants
- GET  /cotasks                → list all active cotasks
- GET  /cotasks/{id}           → get a single cotask with participants
"""

from typing import Optional

from fastapi import APIRouter, HTTPException, Query, Request

from agent_registry.core.agent import (
    AgentNotFoundError,
    AgentService,
    MQTimeoutError,
    MQUnavailableError,
)
from agent_registry.core.message import MessageService
from agent_registry.models.messages import MessageSendRequest, MessageSendResponse

router = APIRouter()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _get_agent_service(request: Request) -> AgentService:
    """Build an AgentService from app.state dependencies."""
    return AgentService(
        mq=request.app.state.mq,
        storage=request.app.state.storage,
        topics_config=request.app.state.topics,
    )


def _require_mq(request: Request) -> None:
    """Raise 503 if the MQ backend is not available."""
    if request.app.state.mq is None:
        raise HTTPException(
            status_code=503,
            detail={"success": False, "error": "MQ backend unavailable", "code": "MQ_UNAVAILABLE"},
        )


def _mq_error_to_http(exc: Exception) -> HTTPException:
    """Convert MQ service exceptions to HTTPException."""
    if isinstance(exc, MQTimeoutError):
        return HTTPException(
            status_code=408,
            detail={"success": False, "error": str(exc), "code": "TIMEOUT"},
        )
    return HTTPException(
        status_code=503,
        detail={"success": False, "error": str(exc), "code": "MQ_UNAVAILABLE"},
    )


async def _parse_json(request: Request) -> dict:
    """Parse request body as JSON or raise 400."""
    try:
        return await request.json()
    except Exception:
        raise HTTPException(
            status_code=400,
            detail={"success": False, "error": "Invalid JSON payload", "code": "INVALID_PAYLOAD"},
        )


# ---------------------------------------------------------------------------
# Agent routes
# ---------------------------------------------------------------------------


@router.post("/agents/register")
async def register_agent(request: Request):
    """Register an agent or update an existing registration."""
    _require_mq(request)
    body = await _parse_json(request)
    try:
        return await _get_agent_service(request).register(body)
    except (MQUnavailableError, MQTimeoutError) as exc:
        raise _mq_error_to_http(exc)


@router.post("/agents/heartbeat")
async def heartbeat(request: Request):
    """Publish an agent heartbeat (fire-and-forget)."""
    _require_mq(request)
    body = await _parse_json(request)
    try:
        await _get_agent_service(request).heartbeat(body)
    except (MQUnavailableError, MQTimeoutError) as exc:
        raise _mq_error_to_http(exc)
    return {"success": True}


@router.post("/agents/deregister")
async def deregister_agent(request: Request):
    """Deregister an agent from the Registry."""
    _require_mq(request)
    body = await _parse_json(request)
    try:
        return await _get_agent_service(request).deregister(body)
    except (MQUnavailableError, MQTimeoutError) as exc:
        raise _mq_error_to_http(exc)


@router.get("/agents")
async def discover_agents(
    request: Request,
    skills: Optional[str] = Query(None, description="Comma-separated skill tags"),
    status: Optional[str] = Query(None, description="Filter by agent status"),
    mac: Optional[str] = Query(None, description="Filter by MAC address"),
    page: int = Query(1, ge=1, description="Page number (1-based)"),
    page_size: int = Query(20, ge=1, le=100, description="Items per page (max 100)"),
):
    """Discover registered agents with optional filters and pagination.

    Reads directly from InMemoryStorage — no MQ round-trip required.
    Available even when the MQ backend is disconnected.
    """
    result = await _get_agent_service(request).discover(skills=skills, status=status, mac=mac)
    agents = result.get("agents", [])
    total = result.get("total", len(agents))
    start = (page - 1) * page_size
    end = start + page_size
    page_agents = agents[start:end]
    return {
        "agents": page_agents,
        "count": len(page_agents),
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/agents/{agent_id}")
async def get_agent(request: Request, agent_id: str):
    """Get the full AgentRecord for a specific agent."""
    try:
        record = await _get_agent_service(request).get(agent_id)
        return record.model_dump()
    except AgentNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail={"success": False, "error": str(exc), "code": "NOT_FOUND"},
        )


@router.patch("/agents/{agent_id}/permissions")
async def update_permissions(request: Request, agent_id: str):
    """Update per-agent permissions for collaboration capabilities."""
    body = await _parse_json(request)
    try:
        return await _get_agent_service(request).update_permissions(agent_id, body)
    except AgentNotFoundError as exc:
        raise HTTPException(
            status_code=404,
            detail={"success": False, "error": str(exc), "code": "NOT_FOUND"},
        )


# ---------------------------------------------------------------------------
# Message routes
# ---------------------------------------------------------------------------


@router.post("/messages/send", response_model=MessageSendResponse)
async def send_message(request: Request, body: MessageSendRequest):
    """Publish a message to one or more a2a topics (fire-and-forget).

    Agent replies are NOT awaited — they will be delivered via WebSocket
    in a future implementation.
    """
    _require_mq(request)

    if not body.topics:
        raise HTTPException(
            status_code=400,
            detail={"success": False, "error": "topics must contain at least one entry", "code": "INVALID_PAYLOAD"},
        )

    return await MessageService(request.app.state.mq).send(body)


# ---------------------------------------------------------------------------
# Collaboration routes (read-only, direct storage — no MQ round-trip)
# ---------------------------------------------------------------------------


@router.get("/discussions")
async def list_discussions(
    request: Request,
    page: int = Query(1, ge=1, description="Page number (1-based)"),
    page_size: int = Query(20, ge=1, le=100, description="Items per page (max 100)"),
):
    """List all active discussion sessions with participants, with pagination."""
    discussions = await request.app.state.storage.list_discussions()
    total = len(discussions)
    start = (page - 1) * page_size
    end = start + page_size
    page_items = discussions[start:end]
    return {
        "discussions": [d.model_dump() for d in page_items],
        "count": len(page_items),
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/discussions/{discussion_id}")
async def get_discussion(request: Request, discussion_id: str):
    """Get a single discussion session by ID, including participants."""
    record = await request.app.state.storage.get_discussion(discussion_id)
    if not record:
        raise HTTPException(
            status_code=404,
            detail={"success": False, "error": f"Discussion '{discussion_id}' not found", "code": "NOT_FOUND"},
        )
    return record.model_dump()


@router.get("/cotasks")
async def list_cotasks(
    request: Request,
    page: int = Query(1, ge=1, description="Page number (1-based)"),
    page_size: int = Query(20, ge=1, le=100, description="Items per page (max 100)"),
):
    """List all active collaborative tasks with participants, with pagination."""
    cotasks = await request.app.state.storage.list_cotasks()
    total = len(cotasks)
    start = (page - 1) * page_size
    end = start + page_size
    page_items = cotasks[start:end]
    return {
        "cotasks": [c.model_dump() for c in page_items],
        "count": len(page_items),
        "total": total,
        "page": page,
        "page_size": page_size,
    }


@router.get("/cotasks/{task_id}")
async def get_cotask(request: Request, task_id: str):
    """Get a single collaborative task by ID, including participants."""
    record = await request.app.state.storage.get_cotask(task_id)
    if not record:
        raise HTTPException(
            status_code=404,
            detail={"success": False, "error": f"Cotask '{task_id}' not found", "code": "NOT_FOUND"},
        )
    return record.model_dump()
