"""Scope binding for local service adapters. Grant objects come only from the host."""

from dataclasses import dataclass

from .plans import _threads


@dataclass(frozen=True)
class Access:
    user_id: str
    threads: tuple[str, ...]
    write: bool = False

    def __post_init__(self):
        object.__setattr__(self, "threads", tuple(_threads(self.user_id, self.threads)))
        if type(self.write) is not bool or any(
            "/" in x or x in (".", "..") for x in self.threads
        ):
            raise ValueError("Invalid service grant")

    def scope(self, thread, *, writing=False):
        if thread not in self.threads or (writing and not self.write):
            raise PermissionError("Scope denied")
        return {"user_id": self.user_id, "thread_id": thread}

    def plan_scope(self, thread=None):
        if not self.write:
            raise PermissionError("Write access required")
        if thread is not None:
            self.scope(thread, writing=True)
        return {
            "user_id": self.user_id,
            "allowed_threads": self.threads if thread is None else (thread,),
        }
