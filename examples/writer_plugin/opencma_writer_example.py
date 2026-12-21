"""Explicit key=value facts only. No network or hidden inference."""

from cma import WriteOp, WriteRequest, WriterSpec


def propose(request: WriteRequest):
    key, sep, value = request.text.partition("=")
    if not sep:
        return ()
    key = key.strip()
    revision = next((r.revision for r in request.records if r.key == key), 0)
    return (WriteOp(key, value.strip(), revision, "explicit"),)


WRITER = WriterSpec("example", "example.1", propose, 1, requires=("key", "revision"))
