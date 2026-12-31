from fastapi import APIRouter

from app.api.v1 import (
    admin,
    auth,
    customers,
    events,
    membership_requests,
    memberships,
    notifications,
    payments,
    plans,
    registrations,
)

api_router = APIRouter()
api_router.include_router(auth.router)
api_router.include_router(plans.router)
api_router.include_router(customers.router)
api_router.include_router(registrations.router)
api_router.include_router(membership_requests.router)
api_router.include_router(payments.router)
api_router.include_router(memberships.router)
api_router.include_router(notifications.router)
api_router.include_router(events.router)
api_router.include_router(admin.router)
