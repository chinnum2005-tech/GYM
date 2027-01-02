from io import BytesIO
from pathlib import Path
from typing import Iterable

import qrcode
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.units import mm
from reportlab.lib.utils import ImageReader
from reportlab.pdfgen import canvas

from app.models.entities import GymSettings, Membership, Payment, Registration

LOGO_PATH = Path(__file__).resolve().parents[1] / "assets" / "logo.png"


def _draw_logo(c: canvas.Canvas, x: float, y: float, size: float) -> bool:
    """Draw the MD Fitness circular logo if present; return True if drawn."""
    if not LOGO_PATH.is_file():
        return False
    try:
        c.drawImage(str(LOGO_PATH), x, y, width=size, height=size, mask="auto", preserveAspectRatio=True)
        return True
    except Exception:
        return False

DARK_BG = colors.HexColor("#101114")
CARD_BG = colors.HexColor("#191B20")
ACCENT = colors.HexColor("#C6FF3D")
MUTED = colors.HexColor("#8E929B")
LIGHT_LINE = colors.HexColor("#E5E7EB")


def generate_receipt_pdf(
    *,
    payment: Payment,
    registration: Registration,
    gym: GymSettings,
) -> bytes:
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4

    # Header bar
    c.setFillColor(DARK_BG)
    c.rect(0, h - 105, w, 105, stroke=0, fill=1)
    c.setFillColor(ACCENT)
    c.rect(0, h - 109, w, 4, stroke=0, fill=1)

    has_logo = _draw_logo(c, 42, h - 82, 54)
    text_x = 108 if has_logo else 42

    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 22)
    c.drawString(text_x, h - 50, gym.gym_name.upper())
    c.setFont("Helvetica", 9.5)
    c.setFillColor(MUTED)
    c.drawString(text_x, h - 68, f"{gym.address}, {gym.city}")
    c.drawString(text_x, h - 82, f"{gym.phone}  |  {gym.email}")

    c.setFillColor(ACCENT)
    c.setFont("Helvetica-Bold", 11)
    c.drawRightString(w - 42, h - 46, "PAYMENT RECEIPT")
    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 12)
    c.drawRightString(w - 42, h - 65, payment.receipt_number)
    c.setFont("Helvetica", 9)
    c.setFillColor(MUTED)
    dt_str = (payment.paid_at or payment.created_at).strftime("%d %b %Y, %I:%M %p UTC")
    c.drawRightString(w - 42, h - 82, dt_str)

    y = h - 150
    c.setFillColor(colors.HexColor("#111827"))
    c.setFont("Helvetica-Bold", 11)
    c.drawString(42, y, "BILLED TO")
    c.drawRightString(w - 42, y, "PAYMENT DETAILS")

    y -= 20
    c.setFont("Helvetica", 10)
    c.drawString(42, y, registration.full_name)
    c.drawRightString(w - 42, y, f"Method: {payment.payment_method.value.replace('_', ' ')}")
    y -= 16
    c.setFillColor(colors.HexColor("#4B5563"))
    c.drawString(42, y, registration.email)
    c.drawRightString(w - 42, y, f"Status: {payment.status.value}")
    y -= 16
    c.drawString(42, y, registration.phone)
    ref = payment.gateway_payment_id or payment.offline_reference or payment.gateway_order_id or "-"
    c.drawRightString(w - 42, y, f"Reference: {ref}")
    y -= 16
    c.drawString(42, y, f"Registration: {registration.registration_number}")

    # Line items table
    y -= 42
    c.setFillColor(colors.HexColor("#F3F4F6"))
    c.rect(42, y - 6, w - 84, 24, stroke=0, fill=1)
    c.setFillColor(colors.HexColor("#111827"))
    c.setFont("Helvetica-Bold", 9.5)
    c.drawString(52, y + 2, "DESCRIPTION")
    c.drawRightString(w - 170, y + 2, "DURATION")
    c.drawRightString(w - 52, y + 2, "AMOUNT (INR)")

    y -= 28
    c.setFont("Helvetica", 10)
    c.drawString(52, y, f"{registration.plan_name_snapshot} Membership")
    c.drawRightString(w - 170, y, f"{registration.duration_days_snapshot} Days")
    c.drawRightString(w - 52, y, f"Rs. {registration.original_price:,.2f}")

    c.setStrokeColor(LIGHT_LINE)
    c.line(42, y - 12, w - 42, y - 12)

    y -= 36
    def row(label: str, val: str, bold: bool = False):
        nonlocal y
        c.setFont("Helvetica-Bold" if bold else "Helvetica", 10.5 if bold else 10)
        c.setFillColor(colors.HexColor("#111827") if bold else colors.HexColor("#4B5563"))
        c.drawRightString(w - 170, y, label)
        c.drawRightString(w - 52, y, val)
        y -= 20

    row("Subtotal", f"Rs. {registration.original_price:,.2f}")
    if registration.discount_amount > 0:
        lbl = "Discount"
        if registration.coupon_code_snapshot:
            lbl += f" ({registration.coupon_code_snapshot})"
        row(lbl, f"- Rs. {registration.discount_amount:,.2f}")
    if registration.tax_amount > 0:
        row(f"Tax ({registration.tax_rate}%)", f"Rs. {registration.tax_amount:,.2f}")
    c.setStrokeColor(colors.HexColor("#D1D5DB"))
    c.line(w - 280, y + 12, w - 42, y + 12)
    row("TOTAL PAID", f"Rs. {payment.amount:,.2f}", bold=True)

    if payment.refund_amount > 0:
        row("Refunded", f"- Rs. {payment.refund_amount:,.2f}")

    # Footer
    c.setFillColor(colors.HexColor("#6B7280"))
    c.setFont("Helvetica", 8.5)
    c.drawCentredString(w / 2, 54, "This is a computer-generated receipt issued by " + gym.gym_name + ".")
    c.drawCentredString(w / 2, 40, "No signature required. Historical prices are preserved as recorded at purchase.")

    c.showPage()
    c.save()
    return buf.getvalue()


def generate_membership_card_pdf(
    *,
    membership: Membership,
    member_name: str,
    gym: GymSettings,
    verification_url: str,
) -> bytes:
    buf = BytesIO()
    card_w, card_h = 105 * mm, 66 * mm
    c = canvas.Canvas(buf, pagesize=landscape((card_w, card_h)))

    # Card dark obsidian surface
    c.setFillColor(DARK_BG)
    c.rect(0, 0, card_w, card_h, stroke=0, fill=1)
    c.setFillColor(ACCENT)
    c.rect(0, card_h - 4, card_w, 4, stroke=0, fill=1)

    has_logo = _draw_logo(c, 14, card_h - 36, 26)
    card_text_x = 46 if has_logo else 14

    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 11)
    c.drawString(card_text_x, card_h - 20, gym.gym_name.upper())
    c.setFillColor(ACCENT)
    c.setFont("Helvetica-Bold", 7)
    c.drawString(card_text_x, card_h - 30, "DIGITAL MEMBERSHIP CARD")

    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 14)
    c.drawString(14, card_h - 56, member_name[:26])

    c.setFillColor(MUTED)
    c.setFont("Helvetica", 6.5)
    c.drawString(14, card_h - 72, "MEMBER NO.")
    c.drawString(14, card_h - 97, "PLAN")
    c.drawString(14, card_h - 122, "VALIDITY")
    c.drawString(14, card_h - 147, "STATUS")

    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 8.5)
    c.drawString(14, card_h - 82, membership.membership_number)
    c.drawString(14, card_h - 107, membership.plan_name_snapshot[:24])
    c.setFont("Helvetica", 8)
    c.drawString(
        14,
        card_h - 132,
        f"{membership.start_date.strftime('%d %b %Y')} - {membership.end_date.strftime('%d %b %Y')}",
    )
    c.setFillColor(ACCENT if membership.status.value == "ACTIVE" else colors.HexColor("#F59E0B"))
    c.setFont("Helvetica-Bold", 8.5)
    c.drawString(14, card_h - 157, membership.status.value)

    # QR code containing only non-sensitive verification URL
    qr = qrcode.QRCode(box_size=4, border=1)
    qr.add_data(verification_url)
    qr.make(fit=True)
    img = qr.make_image(fill_color="black", back_color="white")
    img_buf = BytesIO()
    img.save(img_buf, format="PNG")
    img_buf.seek(0)

    qr_size = 76
    qr_x = card_w - qr_size - 16
    qr_y = 26
    c.setFillColor(colors.white)
    c.roundRect(qr_x - 4, qr_y - 4, qr_size + 8, qr_size + 8, 4, stroke=0, fill=1)
    c.drawImage(ImageReader(img_buf), qr_x, qr_y, width=qr_size, height=qr_size)
    c.setFillColor(MUTED)
    c.setFont("Helvetica", 5.5)
    c.drawCentredString(qr_x + qr_size / 2, 14, "SCAN TO VERIFY")

    c.showPage()
    c.save()
    return buf.getvalue()


def generate_revenue_report_pdf(
    *,
    gym: GymSettings,
    title: str,
    date_range_label: str,
    summary_rows: list[tuple[str, str]],
    rows: Iterable[tuple[str, str, str, str, str]],
) -> bytes:
    buf = BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    w, h = A4

    c.setFillColor(DARK_BG)
    c.rect(0, h - 80, w, 80, stroke=0, fill=1)
    c.setFillColor(ACCENT)
    c.rect(0, h - 84, w, 4, stroke=0, fill=1)

    has_logo = _draw_logo(c, 40, h - 64, 44)
    rep_text_x = 94 if has_logo else 40

    c.setFillColor(colors.white)
    c.setFont("Helvetica-Bold", 18)
    c.drawString(rep_text_x, h - 42, f"{gym.gym_name} — {title}")
    c.setFillColor(MUTED)
    c.setFont("Helvetica", 9.5)
    c.drawString(rep_text_x, h - 60, date_range_label)

    y = h - 115
    c.setFillColor(colors.HexColor("#111827"))
    c.setFont("Helvetica-Bold", 10.5)
    c.drawString(40, y, "SUMMARY")
    y -= 18
    c.setFont("Helvetica", 10)
    for k, v in summary_rows:
        c.drawString(48, y, k)
        c.drawRightString(w - 48, y, v)
        y -= 16

    y -= 16
    c.setFillColor(colors.HexColor("#F3F4F6"))
    c.rect(40, y - 5, w - 80, 20, stroke=0, fill=1)
    c.setFillColor(colors.HexColor("#111827"))
    c.setFont("Helvetica-Bold", 8.5)
    headers = ["Date", "Receipt", "Customer", "Method", "Amount (INR)"]
    xs = [46, 118, 225, 385, w - 46]
    for idx, head in enumerate(headers):
        if idx == 4:
            c.drawRightString(xs[idx], y + 2, head)
        else:
            c.drawString(xs[idx], y + 2, head)
    y -= 20

    c.setFont("Helvetica", 8.5)
    for r in rows:
        if y < 55:
            c.showPage()
            y = h - 50
            c.setFont("Helvetica", 8.5)
        c.setFillColor(colors.HexColor("#1F2937"))
        c.drawString(xs[0], y, r[0])
        c.drawString(xs[1], y, r[1])
        c.drawString(xs[2], y, r[2][:28])
        c.drawString(xs[3], y, r[3])
        c.drawRightString(xs[4], y, r[4])
        y -= 15

    c.showPage()
    c.save()
    return buf.getvalue()
