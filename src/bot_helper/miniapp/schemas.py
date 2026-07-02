from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


class AuthVerifyRequest(BaseModel):
    init_data: str = Field(min_length=1)


class MiniAppUserResponse(BaseModel):
    telegram_id: int
    first_name: str | None = None
    username: str | None = None
    role: str


class AuthVerifyResponse(BaseModel):
    user: MiniAppUserResponse
    is_allowed: bool


class ConfigResponse(BaseModel):
    timezone: str
    allowed_meeting_durations: list[int]
    booking_horizon_days: int
    default_duration_minutes: int


class SlotResponse(BaseModel):
    start_at: datetime
    end_at: datetime
    local_date: str
    local_start_time: str
    local_end_time: str
    label: str


class SlotsResponse(BaseModel):
    date: str
    duration_minutes: int
    slots: list[SlotResponse]


class CreateMeetingRequestRequest(BaseModel):
    start_at: datetime
    duration_minutes: int
    title: str
    email: str
    description: str | None = None


class MeetingRequestResponse(BaseModel):
    id: UUID
    status: str
    title: str
    email: str
    description: str | None
    start_at: datetime
    end_at: datetime
    local_date_label: str
    local_time_label: str
    duration_minutes: int
    google_event_link: str | None
    google_meet_link: str | None
    created_at: datetime | None = None


class MeetingRequestEnvelope(BaseModel):
    request: MeetingRequestResponse


class MeetingRequestsResponse(BaseModel):
    requests: list[MeetingRequestResponse]

