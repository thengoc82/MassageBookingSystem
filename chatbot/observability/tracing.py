from contextvars import ContextVar
from uuid import uuid4

trace_id_var: ContextVar[str] = ContextVar("trace_id", default="")
operation_id_var: ContextVar[str] = ContextVar("operation_id", default="")


def get_trace_id() -> str:
    """Return the current trace_id."""
    return trace_id_var.get()


def set_trace_id(value: str) -> None:
    """Set the current trace_id."""
    trace_id_var.set(value)


def get_operation_id() -> str:
    return operation_id_var.get()


def set_operation_id(value: str) -> None:
    operation_id_var.set(value)


def generate_trace_id() -> str:
    """Generate a new trace_id."""
    return str(uuid4())
