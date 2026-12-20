"""An answer absent from the initial ranking can be recovered from the history."""

from cma import Turn, project

stamp = "2024/03/01 (Fri) 10:00"
history = {
    "a": Turn("a", "Leo", "Did you finish the poster?", stamp, 1, 1),
    "b": Turn("b", "Mia", "I finished the poster yesterday.", stamp, 1, 2),
    "c": Turn("c", "Mia", "I like the blue version.", stamp, 2, 1),
}
result = project("When did Mia finish the poster?", history, ["a", "c"])
print("Ranked IDs:", result.ranked_ids)
print("Links:", result.links)
print(result.context)
print("Sources:", result.events)
