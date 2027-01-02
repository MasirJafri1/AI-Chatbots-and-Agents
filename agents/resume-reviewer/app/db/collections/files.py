from datetime import datetime
from pydantic import Field
from typing import NotRequired, Optional, TypedDict
from pymongo.asynchronous.collection import AsyncCollection
from ..db import database

JOB_STATUS_SAVING = "saving"
JOB_STATUS_QUEUED = "queued"
JOB_STATUS_PROCESSING = "processing"
JOB_STATUS_COMPLETED = "completed"
JOB_STATUS_FAILED = "failed"

VALID_JOB_STATUSES = frozenset(
    {
        JOB_STATUS_SAVING,
        JOB_STATUS_QUEUED,
        JOB_STATUS_PROCESSING,
        JOB_STATUS_COMPLETED,
        JOB_STATUS_FAILED,
    }
)

TERMINAL_JOB_STATUSES = frozenset(
    {
        JOB_STATUS_COMPLETED,
        JOB_STATUS_FAILED,
    }
)

ALLOWED_JOB_TRANSITIONS: dict[str, frozenset[str]] = {
    JOB_STATUS_SAVING: frozenset({JOB_STATUS_QUEUED, JOB_STATUS_FAILED}),
    JOB_STATUS_QUEUED: frozenset({JOB_STATUS_PROCESSING, JOB_STATUS_FAILED}),
    JOB_STATUS_PROCESSING: frozenset(
        {
            JOB_STATUS_PROCESSING,
            JOB_STATUS_QUEUED,
            JOB_STATUS_COMPLETED,
            JOB_STATUS_FAILED,
        }
    ),
    JOB_STATUS_COMPLETED: frozenset(),
    JOB_STATUS_FAILED: frozenset(),
}


def allowed_source_statuses(target_status: str) -> list[str]:
    """Return all valid source statuses that may transition to target_status."""
    if target_status not in VALID_JOB_STATUSES:
        raise ValueError(f"Unsupported job status: {target_status}")
    return sorted(
        source
        for source, targets in ALLOWED_JOB_TRANSITIONS.items()
        if target_status in targets
    )


def is_valid_transition(current_status: str, target_status: str) -> bool:
    """Return True if transitioning from current_status to target_status is allowed."""
    if current_status not in VALID_JOB_STATUSES or target_status not in VALID_JOB_STATUSES:
        return False
    return target_status in ALLOWED_JOB_TRANSITIONS[current_status]


class FileSchema(TypedDict):
    name: str = Field(..., description="Name of the file")
    status: str = Field(..., description="Status of the file")
    result: Optional[str] = Field(None, description="The result from AI")
    stage: NotRequired[Optional[str]]
    error: NotRequired[Optional[str]]
    attempts: NotRequired[int]
    processing_started_at: NotRequired[Optional[datetime]]
    claim_token: NotRequired[str]


COLLECTION_NAME = "files"
files_collection: AsyncCollection = database[COLLECTION_NAME]
