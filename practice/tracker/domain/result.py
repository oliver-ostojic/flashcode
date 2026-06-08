from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Result:
    """Uniform return type for domain operations that can fail."""

    ok: bool
    value: object = None
    errors: list[str] = field(default_factory=list)


def ok(value: object = None) -> Result:
    """Construct a successful Result."""
    return Result(ok=True, value=value)


def err(*errors: str) -> Result:
    """Construct a failed Result with one or more error messages."""
    return Result(ok=False, errors=list(errors))
