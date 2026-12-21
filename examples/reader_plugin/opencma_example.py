"""Standalone packaging example. Only the public API is imported."""

from cma import ReadDecision, ReaderSpec, ReadRequest, ReadResult


def project(request: ReadRequest) -> ReadResult:
    # Echo the first complete eligible record that fits. A real reader can
    # perform its own ranking here while preserving IDs and the budget.
    choices = []
    for row in request.records:
        if request.count_tokens(row.text) <= request.budget:
            choices.append(ReadDecision(row.id, "include", "first_fit"))
            return ReadResult(
                row.text,
                ((row.id, 1.0),),
                route="first-fitting",
                decisions=tuple(choices),
            )
        choices.append(ReadDecision(row.id, "exclude", "budget"))
    return ReadResult("", (), route="abstain", decisions=tuple(choices))


READER = ReaderSpec(
    name="example",
    revision="example.1",
    api_version=1,
    requires=("id", "text"),
    project=project,
)
