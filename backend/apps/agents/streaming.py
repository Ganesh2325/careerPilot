"""Server-Sent Events for workflow progress.

Frames are ``id: <sequence>\\nevent: <type>\\ndata: <json>\\n\\n``. The stream replays events after the
client's ``Last-Event-ID`` (or ``?after=``), polls the event table once a second, sends a heartbeat
comment every 15 seconds, and closes once the workflow is terminal and every event has been sent.
Under ASGI it is an async generator; under WSGI a sync generator that ends after 55 seconds (the
client reconnects with ``Last-Event-ID``), so a WSGI worker is never held indefinitely.
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator, Callable, Iterator
from typing import Any

from asgiref.sync import sync_to_async

from .models import TERMINAL_WORKFLOW, AgentWorkflow, AgentWorkflowEvent
from .presenters import event_dict

POLL_INTERVAL_S = 1.0
HEARTBEAT_S = 15.0
WSGI_MAX_LIFETIME_S = 55.0
ASGI_MAX_LIFETIME_S = 30 * 60.0
BATCH = 200


def format_frame(event: dict[str, Any]) -> str:
    data = json.dumps(event, separators=(",", ":"), default=str)
    return f"id: {event['sequence']}\nevent: {event['type']}\ndata: {data}\n\n"


def fetch_events(workflow_id: Any, after: int, limit: int = BATCH) -> tuple[list[dict[str, Any]], bool]:
    """Events after ``after`` and whether the workflow is terminal (status read first, so a terminal
    status guarantees every event of the workflow is already committed)."""
    status = AgentWorkflow.objects.filter(pk=workflow_id).values_list("status", flat=True).first()
    rows = AgentWorkflowEvent.objects.filter(workflow_id=workflow_id, sequence__gt=after).order_by("sequence")[:limit]
    return [event_dict(e) for e in rows], status is None or status in TERMINAL_WORKFLOW


def sync_stream(
    workflow_id: Any,
    after: int,
    *,
    poll_s: float = POLL_INTERVAL_S,
    heartbeat_s: float = HEARTBEAT_S,
    max_lifetime_s: float = WSGI_MAX_LIFETIME_S,
    clock: Callable[[], float] = time.monotonic,
    sleep: Callable[[float], None] = time.sleep,
) -> Iterator[str]:
    started = last_beat = clock()
    yield "retry: 3000\n\n"
    while True:
        events, terminal = fetch_events(workflow_id, after)
        for event in events:
            after = event["sequence"]
            yield format_frame(event)
        if terminal and len(events) < BATCH:
            return
        if events:
            continue
        now = clock()
        if now - started >= max_lifetime_s:
            yield ": stream lifetime reached; reconnect with Last-Event-ID\n\n"
            return
        if now - last_beat >= heartbeat_s:
            last_beat = now
            yield ": heartbeat\n\n"
        sleep(poll_s)


async def async_stream(
    workflow_id: Any,
    after: int,
    *,
    poll_s: float = POLL_INTERVAL_S,
    heartbeat_s: float = HEARTBEAT_S,
    max_lifetime_s: float = ASGI_MAX_LIFETIME_S,
) -> AsyncIterator[str]:
    fetch = sync_to_async(fetch_events, thread_sensitive=True)
    loop = asyncio.get_running_loop()
    started = last_beat = loop.time()
    yield "retry: 3000\n\n"
    while True:
        events, terminal = await fetch(workflow_id, after)
        for event in events:
            after = event["sequence"]
            yield format_frame(event)
        if terminal and len(events) < BATCH:
            return
        if events:
            continue
        now = loop.time()
        if now - started >= max_lifetime_s:
            yield ": stream lifetime reached; reconnect with Last-Event-ID\n\n"
            return
        if now - last_beat >= heartbeat_s:
            last_beat = now
            yield ": heartbeat\n\n"
        await asyncio.sleep(poll_s)
