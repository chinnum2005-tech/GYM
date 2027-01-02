from datetime import date, datetime
from uuid import UUID
from pydantic import BaseModel, EmailStr, Field, field_validator


class CustomerProfileResponse(BaseModel):
    id: UUID
    email: EmailStr
    phone: str
    full_name: str
    date_of_birth: date | None = None
    gender: str | None = None
    address: str | None = None
    emergency_contact_name: str | None = None
    emergency_contact_phone: str | None = None
    fitness_goal: str | None = None
    profile_completed: bool
    is_mobile_verified: bool
    is_active: bool
    created_at: datetime
    updated_at: datetime


class CustomerProfileUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=150)
    date_of_birth: date | None = None
    gender: str | None = Field(default=None, max_length=30)
    address: str | None = Field(default=None, max_length=1000)
    emergency_contact_name: str | None = Field(default=None, max_length=150)
    emergency_contact_phone: str | None = Field(default=None, max_length=20)
    fitness_goal: str | None = Field(default=None, max_length=255)

    @field_validator("emergency_contact_phone")
    @classmethod
    def clean_emergency_phone(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        digits = "".join(ch for ch in v if ch.isdigit())
        if len(digits) < 10 or len(digits) > 15:
            raise ValueError("Enter a valid emergency contact number.")
        return digits


class CompleteProfileRequest(BaseModel):
    date_of_birth: date
    gender: str = Field(..., min_length=1, max_length=30)
    address: str = Field(..., min_length=5, max_length=1000)
    emergency_contact_name: str = Field(..., min_length=2, max_length=150)
    emergency_contact_phone: str = Field(..., min_length=10, max_length=20)
    fitness_goal: str | None = Field(default=None, max_length=255)

    @field_validator("emergency_contact_phone")
    @classmethod
    def clean_complete_emergency_phone(cls, v: str) -> str:
        digits = "".join(ch for ch in v if ch.isdigit())
        if len(digits) < 10 or len(digits) > 15:
            raise ValueError("Enter a valid emergency contact number (10-15 digits).")
        return digits


class AdminCustomerUpdate(BaseModel):
    full_name: str | None = Field(default=None, min_length=2, max_length=150)
    email: EmailStr | None = None
    phone: str | None = Field(default=None, min_length=10, max_length=15)
    date_of_birth: date | None = None
    gender: str | None = Field(default=None, max_length=30)
    address: str | None = Field(default=None, max_length=1000)
    emergency_contact_name: str | None = Field(default=None, max_length=150)
    emergency_contact_phone: str | None = Field(default=None, max_length=20)
    fitness_goal: str | None = Field(default=None, max_length=255)
    is_active: bool | None = None


class DeleteAccountRequest(BaseModel):
    password: str = Field(..., min_length=1, max_length=128)
    confirmation: str = Field(..., min_length=1, max_length=32)
