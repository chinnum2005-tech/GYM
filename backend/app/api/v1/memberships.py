from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.database import get_db
from app.core.security import get_current_user, require_any_permission
from app.models.entities import Membership, User
from app.models.enums import MembershipStatus, UserRole
from app.schemas.commerce import PublicMembershipVerification
from app.services.membership_service import sync_expired_memberships
from app.services.pdf_service import generate_membership_card_pdf
from app.services.pricing import get_or_create_settings

router = APIRouter(prefix="/memberships", tags=["Memberships"])
settings = get_settings()


@router.get("/verify/{qr_code_token}", response_model=PublicMembershipVerification)
def verify_membership_qr(qr_code_token: str, db: Session = Depends(get_db)):
    """Public non-sensitive verification endpoint encoded in membership card QR codes."""
    sync_expired_memberships(db)
    m = db.scalar(select(Membership).where(Membership.qr_code_token == qr_code_token))
    if m is None:
        raise HTTPException(status_code=404, detail="Invalid or unrecognized membership QR code.")
    gs = get_or_create_settings(db)
    # Deleted accounts must always verify as invalid
    is_deleted = m.user is None or m.user.email.endswith("@deleted.invalid")
    if is_deleted:
        return PublicMembershipVerification(
            valid=False,
            membership_number=m.membership_number,
            member_display_name="Deleted Member",
            plan_name=m.plan_name_snapshot,
            status=MembershipStatus.CANCELLED,
            start_date=m.start_date,
            end_date=m.end_date,
            gym_name=gs.gym_name,
        )
    # Display only first name + last initial for privacy
    raw_name = m.user.customer_profile.full_name if (m.user and m.user.customer_profile) else "Member"
    parts = raw_name.strip().split()
    display_name = parts[0] if len(parts) == 1 else f"{parts[0]} {parts[-1][0]}."
    return PublicMembershipVerification(
        valid=m.status == MembershipStatus.ACTIVE and bool(m.user and m.user.is_active),
        membership_number=m.membership_number,
        member_display_name=display_name,
        plan_name=m.plan_name_snapshot,
        status=m.status,
        start_date=m.start_date,
        end_date=m.end_date,
        gym_name=gs.gym_name,
    )


@router.get("/{membership_id}/card.pdf")
def download_membership_card_pdf(
    membership_id: UUID,
    user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    m = db.get(Membership, membership_id)
    if m is None:
        raise HTTPException(status_code=404, detail="Membership not found.")
    if user.role == UserRole.CUSTOMER and m.user_id != user.id:
        raise HTTPException(status_code=403, detail="Access denied.")
    if m.user is None or m.user.email.endswith("@deleted.invalid"):
        raise HTTPException(
            status_code=404,
            detail="This membership card is invalid because the member account was deleted.",
        )
    if user.role == UserRole.CUSTOMER and m.status != MembershipStatus.ACTIVE:
        raise HTTPException(
            status_code=403,
            detail="Digital membership card is only available while your membership is ACTIVE.",
        )

    require_any_permission(db, user, "manage_memberships", "view_customers")

    gs = get_or_create_settings(db)
    member_name = m.user.customer_profile.full_name if (m.user and m.user.customer_profile) else m.user.email
    verify_url = f"{settings.FRONTEND_BASE_URL.rstrip('/')}/verify/{m.qr_code_token}"
    pdf_bytes = generate_membership_card_pdf(
        membership=m,
        member_name=member_name,
        gym=gs,
        verification_url=verify_url,
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="membership-card-{m.membership_number}.pdf"'
        },
    )
