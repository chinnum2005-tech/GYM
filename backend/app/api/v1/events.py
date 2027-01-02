from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from app.core.config import get_settings
from app.core.events import event_broker

router = APIRouter(prefix="/events", tags=["Real-Time Sync"])


@router.get("/stream")
async def stream_events():
    """Server-Sent Events endpoint emitting lightweight cache invalidation signals.

    Contains no PII or secrets; triggers React Query refetches across Customer and
    Admin portals so plan prices, coupons, and dashboards sync within ~1 second.
    """
    if event_broker.subscriber_count >= get_settings().MAX_EVENT_SUBSCRIBERS:
        raise HTTPException(status_code=503, detail="Live updates are busy. Please try again shortly.")
    return StreamingResponse(
        event_broker.subscribe(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
