import uuid
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator


class AdminCustomerUpdate(BaseModel):
    is_active: bool | None = Field(default=None, alias="isActive")
    reason: str = Field(min_length=3, max_length=500)

    model_config = ConfigDict(populate_by_name=True)


class AdminProviderUpdate(BaseModel):
    is_active: bool | None = Field(default=None, alias="isActive")
    reason: str = Field(min_length=3, max_length=500)

    model_config = ConfigDict(populate_by_name=True)


class VerificationDecision(BaseModel):
    decision: Literal["APPROVED", "REJECTED", "NEEDS_INFORMATION"]
    reason: str = Field(min_length=3, max_length=1000)


class AdminJobUpdate(BaseModel):
    status: Literal["CANCELLED"] | None = None
    reason: str = Field(min_length=3, max_length=500)


class AdminCaseUpdate(BaseModel):
    status: (
        Literal[
            "OPEN",
            "UNDER_REVIEW",
            "WAITING_CUSTOMER",
            "WAITING_PROVIDER",
            "RESOLVED",
            "CLOSED",
        ]
        | None
    ) = None
    priority: Literal["LOW", "NORMAL", "HIGH", "URGENT"] | None = None
    assigned_to_me: bool | None = Field(default=None, alias="assignedToMe")
    reason: str = Field(min_length=3, max_length=1000)

    model_config = ConfigDict(populate_by_name=True)


class SupportReply(BaseModel):
    message: str = Field(min_length=1, max_length=5000)

    @field_validator("message")
    @classmethod
    def message_not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("Message cannot be blank.")
        return value.strip()


class CategoryCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    slug: str = Field(
        min_length=2, max_length=120, pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$"
    )
    description: str | None = Field(default=None, max_length=2000)
    parent_id: uuid.UUID | None = Field(default=None, alias="parentId")
    sort_order: int = Field(default=0, alias="sortOrder", ge=0, le=100000)

    model_config = ConfigDict(populate_by_name=True)


class CategoryUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=2, max_length=120)
    slug: str | None = Field(
        default=None,
        min_length=2,
        max_length=120,
        pattern=r"^[a-z0-9]+(?:-[a-z0-9]+)*$",
    )
    description: str | None = Field(default=None, max_length=2000)
    parent_id: str | None = Field(default=None, alias="parentId")
    sort_order: int | None = Field(default=None, alias="sortOrder", ge=0, le=100000)
    is_active: bool | None = Field(default=None, alias="isActive")

    model_config = ConfigDict(populate_by_name=True)


class SettingsUpdate(BaseModel):
    settings: dict[str, Any] = Field(min_length=1)
