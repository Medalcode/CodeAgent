"""
Core domain types for SDD Contract system.
"""
from dataclasses import dataclass
from enum import Enum
from typing import Any


class TaskType(Enum):
    """Task classification types."""
    CHAT = "CHAT"
    ACTION = "ACTION"
    FEATURE = "FEATURE"
    RECOVERY = "RECOVERY"


class VerificationState(Enum):
    """Verification result states."""
    PASS = "PASS"
    NOT_REQUIRED = "NOT_REQUIRED"
    FAIL = "FAIL"
    ERROR = "ERROR"
    TIMEOUT = "TIMEOUT"
    NOT_RUN = "NOT_RUN"
    BLOCKED = "BLOCKED"


class TaskLifecycleState(Enum):
    """Canonical lifecycle states persisted for a task.

    ``CREATED`` is kept as a legacy persisted alias for :attr:`PENDING` so old
    databases and UI payloads remain compatible.
    """
    PENDING = "PENDING"
    RUNNING = "RUNNING"
    PAUSED = "PAUSED"
    COMPLETED = "COMPLETED"
    FAILED = "FAILED"
    BLOCKED = "BLOCKED"
    CANCELLED = "CANCELLED"


LEGACY_LIFECYCLE_ALIASES: dict[str, TaskLifecycleState] = {
    "CREATED": TaskLifecycleState.PENDING,
    "RESUMING": TaskLifecycleState.RUNNING,
}

TERMINAL_LIFECYCLE_STATES: frozenset[TaskLifecycleState] = frozenset({
    TaskLifecycleState.COMPLETED,
    TaskLifecycleState.CANCELLED,
})

ALLOWED_LIFECYCLE_TRANSITIONS: dict[TaskLifecycleState, frozenset[TaskLifecycleState]] = {
    TaskLifecycleState.PENDING: frozenset({
        TaskLifecycleState.RUNNING,
        TaskLifecycleState.PAUSED,
        TaskLifecycleState.BLOCKED,
        TaskLifecycleState.FAILED,
        TaskLifecycleState.CANCELLED,
    }),
    TaskLifecycleState.RUNNING: frozenset({
        TaskLifecycleState.RUNNING,
        TaskLifecycleState.PAUSED,
        TaskLifecycleState.COMPLETED,
        TaskLifecycleState.FAILED,
        TaskLifecycleState.BLOCKED,
        TaskLifecycleState.CANCELLED,
    }),
    TaskLifecycleState.PAUSED: frozenset({
        TaskLifecycleState.PAUSED,
        TaskLifecycleState.RUNNING,
        TaskLifecycleState.BLOCKED,
        TaskLifecycleState.CANCELLED,
    }),
    TaskLifecycleState.BLOCKED: frozenset({
        TaskLifecycleState.RUNNING,
        TaskLifecycleState.CANCELLED,
    }),
    TaskLifecycleState.FAILED: frozenset({
        TaskLifecycleState.RUNNING,
        TaskLifecycleState.CANCELLED,
    }),
    TaskLifecycleState.COMPLETED: frozenset(),
    TaskLifecycleState.CANCELLED: frozenset(),
}


class BlockReasonCode(Enum):
    """Infrastructure / policy reasons that legitimately block a task."""
    MISSING_DEPENDENCY = "MISSING_DEPENDENCY"
    LOCAL_MODEL_UNAVAILABLE = "LOCAL_MODEL_UNAVAILABLE"
    VERIFIER_UNAVAILABLE = "VERIFIER_UNAVAILABLE"
    PERMISSION_REQUIRED = "PERMISSION_REQUIRED"
    MISSING_CONFIGURATION = "MISSING_CONFIGURATION"
    SECURITY_RESTRICTION = "SECURITY_RESTRICTION"
    EXTERNAL_DEPENDENCY_UNREACHABLE = "EXTERNAL_DEPENDENCY_UNREACHABLE"
    UNKNOWN = "UNKNOWN"


def normalize_lifecycle_status(status: str | TaskLifecycleState | None) -> TaskLifecycleState | None:
    """Normalize persisted status strings (including legacy aliases)."""
    if status is None:
        return None
    if isinstance(status, TaskLifecycleState):
        return status
    raw = str(status).strip().upper()
    if raw in LEGACY_LIFECYCLE_ALIASES:
        return LEGACY_LIFECYCLE_ALIASES[raw]
    try:
        return TaskLifecycleState(raw)
    except ValueError:
        return None


def is_lifecycle_transition_allowed(
    current: str | TaskLifecycleState | None,
    target: str | TaskLifecycleState | None,
) -> bool:
    """Return True when ``current -> target`` is a canonical transition."""
    current_state = normalize_lifecycle_status(current)
    target_state = normalize_lifecycle_status(target)
    if current_state is None or target_state is None:
        return False
    return target_state in ALLOWED_LIFECYCLE_TRANSITIONS.get(current_state, frozenset())


class ToolType(Enum):
    """Tool categorization for policy enforcement."""
    FILESYSTEM = "filesystem"
    TERMINAL = "terminal"
    VERIFICATION = "verification"
    REPLANNING = "replanning"
    CONVERSATION = "conversation"
    UI = "ui"
    TEST_RUNNER = "test_runner"
    DEBUGGER = "debugger"


@dataclass
class TaskClassification:
    """Result of task classification."""
    task_type: TaskType
    confidence: float
    classification_reason: str
    metadata: dict[str, Any]
