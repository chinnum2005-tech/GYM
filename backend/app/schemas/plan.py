from datetime import datetime
from decimal import Decimal
from uuid import UUID
from pydantic import BaseModel, Field, model_validator

from app.models.enums import DiscountType


class PlanBase(BaseModel):
    name: str = Field(..., min_length=2, max_length=120)
    category: str = Field(default="GENERAL", min_length=2, max_length=60)
    description: str = Field(default="", max_length=2000)
    duration_days: int = Field(..., gt=0, le=3650)
    original_price: Decimal = Field(..., ge=0)
    offer_price: Decimal | None = Field(default=None, ge=0)
    admission_fee: Decimal = Field(default=Decimal("0.00"), ge=0)
    facilities: list[str] = Field(default_factory=list)
    is_featured: bool = False
    is_active: bool = True
    sort_order: int = 0

    @model_validator(mode="after")
    def validate_offer(self):
        if self.offer_price is not None and self.offer_price > self.original_price:
            raise ValueError("Offer price cannot exceed original price.")
        self.category = (self.category or "GENERAL").strip().upper()
        return self


class PlanCreate(PlanBase):
    pass


class PlanUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    category: str | None = Field(default=None, min_length=2, max_length=60)
    description: str | None = Field(default=None, max_length=2000)
    duration_days: int | None = Field(default=None, gt=0, le=3650)
    original_price: Decimal | None = Field(default=None, ge=0)
    offer_price: Decimal | None = Field(default=None, ge=0)
    admission_fee: Decimal | None = Field(default=None, ge=0)
    clear_offer_price: bool = False
    facilities: list[str] | None = None
    is_featured: bool | None = None
    is_active: bool | None = None
    is_archived: bool | None = None
    sort_order: int | None = None


class PlanStatusPatch(BaseModel):
    is_active: bool | None = None
    is_archived: bool | None = None


class PlanResponse(BaseModel):
    id: UUID
    name: str
    slug: str
    category: str = "GENERAL"
    description: str
    duration_days: int
    original_price: Decimal
    offer_price: Decimal | None = None
    effective_price: Decimal
    admission_fee: Decimal = Decimal("0.00")
    total_with_admission: Decimal = Decimal("0.00")
    discount_amount: Decimal
    discount_percentage: int
    facilities: list[str]
    is_featured: bool
    is_active: bool
    is_archived: bool
    sort_order: int
    created_at: datetime
    updated_at: datetime


class CouponCreate(BaseModel):
    code: str | None = Field(default=None, max_length=50)
    name: str = Field(..., min_length=2, max_length=150)
    description: str | None = Field(default=None, max_length=1000)
    discount_type: DiscountType
    discount_value: Decimal = Field(..., ge=0)
    applicable_plan_ids: list[UUID] = Field(default_factory=list)
    start_date: datetime
    end_date: datetime
    max_usage_limit: int | None = Field(default=None, ge=1)
    per_customer_limit: int = Field(default=1, ge=1)
    min_purchase_amount: Decimal = Field(default=Decimal("0.00"), ge=0)
    allow_stacking: bool = False
    is_auto_apply: bool = False
    is_active: bool = True

    @model_validator(mode="after")
    def validate_dates_and_value(self):
        if self.end_date <= self.start_date:
            raise ValueError("End date must be after start date.")
        if self.discount_type == DiscountType.PERCENTAGE and self.discount_value > Decimal("100"):
            raise ValueError("Percentage discount cannot exceed 100.")
        if self.code:
            self.code = self.code.strip().upper()
        return self


class CouponUpdate(BaseModel):
    code: str | None = Field(default=None, max_length=50)
    name: str | None = Field(default=None, min_length=2, max_length=150)
    description: str | None = Field(default=None, max_length=1000)
    discount_type: DiscountType | None = None
    discount_value: Decimal | None = Field(default=None, ge=0)
    applicable_plan_ids: list[UUID] | None = None
    start_date: datetime | None = None
    end_date: datetime | None = None
    max_usage_limit: int | None = None
    per_customer_limit: int | None = Field(default=None, ge=1)
    min_purchase_amount: Decimal | None = Field(default=None, ge=0)
    allow_stacking: bool | None = None
    is_auto_apply: bool | None = None
    is_active: bool | None = None


class CouponResponse(BaseModel):
    id: UUID
    code: str | None = None
    name: str
    description: str | None = None
    discount_type: DiscountType
    discount_value: Decimal
    applicable_plan_ids: list[str]
    start_date: datetime
    end_date: datetime
    max_usage_limit: int | None = None
    per_customer_limit: int
    used_count: int
    min_purchase_amount: Decimal
    allow_stacking: bool
    is_auto_apply: bool
    is_active: bool
    created_at: datetime
    updated_at: datetime


class PricingQuoteRequest(BaseModel):
    plan_id: UUID
    coupon_code: str | None = None


class PricingQuoteResponse(BaseModel):
    plan_id: UUID
    plan_name: str
    plan_category: str = "GENERAL"
    duration_days: int
    original_price: Decimal
    base_price: Decimal
    admission_fee: Decimal = Decimal("0.00")
    plan_discount: Decimal
    coupon_discount: Decimal
    total_discount: Decimal
    subtotal_after_discount: Decimal
    tax_name: str
    tax_rate: Decimal
    tax_amount: Decimal
    final_amount: Decimal
    applied_coupon_code: str | None = None
    applied_coupon_name: str | None = None
    coupon_error: str | None = None
