"""Agent REST API routes.

Implements the REST gateway endpoints that translate HTTP requests into MQ
messages and return responses. Routes access `mq` and `storage` from
`request.app.state` (set by the app factory).

Endpoints:
- POST /agents/register: Register an agent via MQ request-reply
- POST /agents/heartbeat: Publish heartbeat to MQ (fire-and-forget)
- POST /agents/deregister: Deregister an agent via MQ request-reply
- GET /agents: Discover agents via MQ request-reply with query filters
- GET /agents/{agent_id}: Lookup agent directly from storage
- PATCH /agents/{agent_id}/permissions: Update agent permissions in storage
"""

import json
from typing import Optional

from fastapi import APIRouter, HTTPException, Query, Request

from agent_registry.models.envelope import RegistryEnvelope

router = APIRouter()


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------


async def _mq_request(request: Request, subject: str, payload: dict) -> dict:
    """Send a request-reply via MQ and return the parsed response payload.

    Wraps the payload in a RegistryEnvelope, sends it to the specified MQ
    subject, and parses the response.

    Raises:
        HTTPException 503: If MQ backend is None or connection fails.
        HTTPException 408: If MQ request times out.
    """
    mq = request.app.state.mq
    if mq is None:
        raise HTTPException(
            status_code=503,
            detail={
                "success": False,
                "error": "MQ backend unavailable",
                "code": "MQ_UNAVAILABLE",
            },
        )

    inbox = mq.new_inbox()
    envelope = RegistryEnvelope(
        source="rest-gateway",
        action=subject.split(".")[-1],
        resource_type="agent",
        payload=payload,
        reply_to=inbox,
    )

    try:
        response_bytes = await mq.request(
            subject,
            envelope.model_dump_json().encode(),
            timeout=5.0,
            reply_to=inbox,
        )
    except TimeoutError:
        raise HTTPException(
            status_code=408,
            detail={
                "success": False,
                "error": "MQ request timed out",
                "code": "TIMEOUT",
            },
        )
    except Exception as e:
        raise HTTPException(
            status_code=503,
            detail={
                "success": False,
                "error": f"MQ unavailable: {e}",
                "code": "MQ_UNAVAILABLE",
            },
        )

    response_envelope = json.loads(response_bytes)
    return response_envelope.get("payload", {})


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------


@router.post("/agents/register")
async def register_agent(request: Request):
    """Register an agent or update an existing registration.

    Validates the request body, wraps it in a RegistryEnvelope, sends a
    request-reply to the configured register subject, and returns the response.
    """
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(
            status_code=400,
            detail={
                "success": False,
                "error": "Invalid JSON payload",
                "code": "INVALID_PAYLOAD",
            },
        )

    topics = request.app.state.topics
    subject = topics.agent_register if topics else "registry.agent.register"
    result = await _mq_request(request, subject, body)
    return result


@router.post("/agents/heartbeat")
async def heartbeat(request: Request):
    """Publish an agent heartbeat to MQ (fire-and-forget).

    Validates the request body, wraps it in a RegistryEnvelope, and publishes
    to the configured heartbeat subject. No reply is expected.
    """
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(
            status_code=400,
            detail={
                "success": False,
                "error": "Invalid JSON payload",
                "code": "INVALID_PAYLOAD",
            },
        )

    mq = request.app.state.mq
    if mq is None:
        raise HTTPException(
            status_code=503,
            detail={
                "success": False,
                "error": "MQ backend unavailable",
                "code": "MQ_UNAVAILABLE",
            },
        )

    envelope = RegistryEnvelope(
        source="rest-gateway",
        action="heartbeat",
        resource_type="agent",
        payload=body,
    )

    topics = request.app.state.topics
    subject = topics.agent_heartbeat if topics else "registry.agent.heartbeat"

    try:
        await mq.publish(subject, envelope.model_dump_json().encode())
    except Exception as e:
        raise HTTPException(
            status_code=503,
            detail={
                "success": False,
                "error": f"MQ unavailable: {e}",
                "code": "MQ_UNAVAILABLE",
            },
        )

    return {"success": True}


@router.post("/agents/deregister")
async def deregister_agent(request: Request):
    """Deregister an agent from the Registry.

    Validates the request body, wraps it in a RegistryEnvelope, sends a
    request-reply to the configured deregister subject, and returns the response.
    """
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(
            status_code=400,
            detail={
                "success": False,
                "error": "Invalid JSON payload",
                "code": "INVALID_PAYLOAD",
            },
        )

    topics = request.app.state.topics
    subject = topics.agent_deregister if topics else "registry.agent.deregister"
    result = await _mq_request(request, subject, body)
    return result


@router.get("/agents")
async def discover_agents(
    request: Request,
    skills: Optional[str] = Query(
        None, description="Comma-separated skill tags"
    ),
    status: Optional[str] = Query(None, description="Filter by agent status"),
    mac: Optional[str] = Query(None, description="Filter by MAC address"),
):
    """Discover registered agents with optional filters.

    Translates query parameters into a discover payload, sends a request-reply
    to the configured discover subject, and returns the matching agents list.
    """
    payload: dict = {}
    if skills:
        payload["filter_skills"] = [s.strip() for s in skills.split(",")]
    if status:
        payload["filter_status"] = status
    if mac:
        payload["filter_mac"] = mac

    topics = request.app.state.topics
    subject = topics.agent_discover if topics else "registry.agent.discover"
    result = await _mq_request(request, subject, payload)
    return result


@router.get("/agents/{agent_id}")
async def get_agent(request: Request, agent_id: str):
    """Get the full AgentRecord for a specific agent.

    Looks up the agent directly from storage (no MQ round-trip needed).
    """
    storage = request.app.state.storage
    record = await storage.get_agent(agent_id)
    if not record:
        raise HTTPException(
            status_code=404,
            detail={
                "success": False,
                "error": f"Agent '{agent_id}' not found",
                "code": "NOT_FOUND",
            },
        )
    return record.model_dump()


@router.patch("/agents/{agent_id}/permissions")
async def update_permissions(request: Request, agent_id: str):
    """Update per-agent permissions for collaboration capabilities.

    Accepts a JSON body with allow_create_discussion and/or allow_create_cotask
    boolean fields. Updates the agent's permissions in storage.
    """
    storage = request.app.state.storage

    try:
        body = await request.json()
    except Exception:
        raise HTTPException(
            status_code=400,
            detail={
                "success": False,
                "error": "Invalid JSON payload",
                "code": "INVALID_PAYLOAD",
            },
        )

    record = await storage.get_agent(agent_id)
    if not record:
        raise HTTPException(
            status_code=404,
            detail={
                "success": False,
                "error": f"Agent '{agent_id}' not found",
                "code": "NOT_FOUND",
            },
        )

    # Update permissions fields if provided
    if "allow_create_discussion" in body:
        record.permissions.allow_create_discussion = body[
            "allow_create_discussion"
        ]
    if "allow_create_cotask" in body:
        record.permissions.allow_create_cotask = body["allow_create_cotask"]

    await storage.put_agent(agent_id, record)
    return {"success": True, "permissions": record.permissions.model_dump()}
