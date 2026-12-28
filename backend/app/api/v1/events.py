from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from app.core.events import event_broker

router = APIRouter(prefix="/events", tags=["Real-Time Sync"])


@router.get("/stream")
async def stream_events():
    """Server-Sent Events endpoint emitting lightweight cache invalidation signals.

    Contains no PII or secrets; triggers React Query refetches across Customer and
    Admin portals so plan prices, coupons, and dashboards sync within ~1 second.
    """
    return StreamingResponse(
        event_broker.subscribe(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )
