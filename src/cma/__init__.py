"""Context Map Agent. The legacy R10 API remains available."""

from .async_client import AsyncMemory
from .client import Memory
from .memory import MemoryView, project_memory
from .pipeline import Projection, Turn, project
from .plans import PLAN_API, ContextPlan
from .postgres import PostgresStorage
from .readers import (
    READER_API,
    ReadDecision,
    ReaderSpec,
    ReadRecord,
    ReadRequest,
    ReadResult,
    load_reader,
)
from .writers import WRITER_API, WriteOp, WriteRequest, WriterSpec, load_writer

__all__ = [
    "PLAN_API",
    "PostgresStorage",
    "ContextPlan",
    "WRITER_API",
    "WriteOp",
    "WriteRequest",
    "WriterSpec",
    "load_writer",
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
