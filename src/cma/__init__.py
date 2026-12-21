"""Context Map Agent. The legacy R10 API remains available."""

from .async_client import AsyncMemory
from .client import Memory
from .memory import MemoryView, project_memory
from .pipeline import Projection, Turn, project
from .readers import (
    READER_API,
    ReadDecision,
    ReaderSpec,
    ReadRecord,
    ReadRequest,
    ReadResult,
    load_reader,
)

__all__ = [
    "AsyncMemory",
    "READER_API",
    "ReadRequest",
    "ReadResult",
    "ReadDecision",
    "ReadRecord",
    "ReaderSpec",
    "load_reader",
    "Memory",
    "MemoryView",
    "Projection",
    "Turn",
    "project",
    "project_memory",
]
