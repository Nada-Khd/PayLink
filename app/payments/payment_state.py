
INITIATED = "INITIATED"
FUNDS_HELD = "FUNDS_HELD"
SENT_TO_BILLER = "SENT_TO_BILLER"
COMPLETED = "COMPLETED"
FAILED = "FAILED"
UNKNOWN = "UNKNOWN"
REJECTED = "REJECTED"
REFUNDED = "REFUNDED"

ALL_STATES = {
    INITIATED, FUNDS_HELD, SENT_TO_BILLER, COMPLETED,
    FAILED, UNKNOWN, REJECTED, REFUNDED
}

# A transition not listed here is forbidden.
ALLOWED_TRANSITIONS = {
    INITIATED: {FUNDS_HELD, FAILED, REJECTED},
    FUNDS_HELD: {SENT_TO_BILLER, FAILED, REJECTED},
    SENT_TO_BILLER: {COMPLETED, FAILED, REJECTED, UNKNOWN},
    UNKNOWN: {COMPLETED, FAILED, REJECTED},
    FAILED: {REFUNDED},
    COMPLETED: set(),
    REJECTED: set(),
    REFUNDED: set(),
}


def normalize_state(state):
    """Return an uppercase state and reject unsupported values."""
    value = str(state).strip().upper()
    if value not in ALL_STATES:
        raise ValueError(f"Unsupported payment state: {state}")
    return value


def can_transition(current_state, new_state):
    """Check whether a state transition is allowed."""
    current = normalize_state(current_state)
    new = normalize_state(new_state)
    return new in ALLOWED_TRANSITIONS[current]


def validate_transition(current_state, new_state):
    """Raise ValueError when a transition is not allowed."""
    current = normalize_state(current_state)
    new = normalize_state(new_state)

    if current == new:
        return

    if not can_transition(current, new):
        raise ValueError(
            f"Payment cannot move from {current} to {new}."
        )


def is_final_state(state):
    """Return True for states that do not normally accept more results."""
    return normalize_state(state) in {
        COMPLETED, FAILED, REJECTED, REFUNDED
    }
