"""Run locally with python examples/versions.py after installing the package."""

from cma import Turn, project_memory


def main():
    transcript = [
        Turn("v1", "user", "My poster color is red.", "2024/03/01 (Fri) 10:00", 1, 0),
        Turn(
            "other",
            "assistant",
            "Blue might work for the other project.",
            "2024/03/01 (Fri) 10:02",
            1,
            1,
        ),
        Turn(
            "v2",
            "user",
            "My poster color is now black.",
            "2024/03/03 (Sun) 10:00",
            2,
            0,
        ),
    ]
    history = {t.id: t for t in transcript}
    for question in [
        "What is my current poster color?",
        "What was my previous poster color?",
    ]:
        view = project_memory(
            question,
            history,
            list(history),
            policy="r33",
            # Use the target tokenizer in production. This offline demo budgets bytes.
            count_tokens=lambda text: len(text.encode("utf-8")),
        )
        print(question)
        print(view.context)
        print("Policy", view.policy, "selected", view.route)
        print(
            "Active version",
            view.active_version,
            "suppressed versions",
            view.inactive_versions,
        )


if __name__ == "__main__":
    main()
