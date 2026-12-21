"""Context Map Agent. The legacy R10 API remains available."""

from .access import Access
from .archive import export_workspace, restore_workspace
from .async_client import AsyncMemory
from .backends import HindsightSession, MemCogClient, WriteUnconfirmed
from .client import Memory
from .engines import (
    ENGINE_API,
    Component,
    EngineSpec,
    RankRequest,
    load_component,
    load_engine,
)
from .federation import external_retriever
from .hub import OpenCMAMemory
from .interchange import FactPage, TransferInterrupted, export_facts
from .leaderboard import leaderboard
from .market import Marketplace
from .memory import MemoryView, project_memory
from .native import mem0_retriever, open_engine
from .pipeline import Projection, Turn, project
from .plans import PLAN_API, ContextPlan
from .postgres import PostgresStorage
from .provider_api import (
    PROVIDER_API,
    HybridEngine,
    ProviderRegistry,
    ProviderSpec,
    discover_providers,
    load_provider,
)
from .readers import (
    READER_API,
    ReadDecision,
    ReaderSpec,
    ReadRecord,
    ReadRequest,
    ReadResult,
    load_reader,
)
from .remote import RemoteProvider, RouterClient
from .router import ROUTER_API, MemoryRouter, ProviderUnavailable, Route
from .selection import AutoPolicy
from .turns import ThreadRoute, ThreadView, TurnRequest
from .writers import WRITER_API, WriteOp, WriteRequest, WriterSpec, load_writer

__all__ = [
    "Access",
    "export_workspace",
    "restore_workspace",
    "AutoPolicy",
    "leaderboard",
    "Marketplace",
    "FactPage",
    "TransferInterrupted",
    "export_facts",
    "OpenCMAMemory",
    "PROVIDER_API",
    "ProviderSpec",
    "ProviderRegistry",
    "discover_providers",
    "load_provider",
    "HybridEngine",
    "ROUTER_API",
    "MemoryRouter",
    "RouterClient",
    "RemoteProvider",
    "Route",
    "ProviderUnavailable",
    "external_retriever",
    "HindsightSession",
    "MemCogClient",
    "WriteUnconfirmed",
    "open_engine",
    "mem0_retriever",
    "ThreadRoute",
    "ThreadView",
    "TurnRequest",
    "ENGINE_API",
    "EngineSpec",
    "Component",
    "RankRequest",
    "load_engine",
    "load_component",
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
