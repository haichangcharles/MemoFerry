"""Isolated invocation of the pinned MemCog source. Run only via MemCogClient."""

import contextlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path


def main(req):
    src = Path(req["src"]).resolve()
    root = Path.cwd().resolve()
    sys.path.insert(0, str(src))
    from config.settings import set_store_root
    from core import llm_client
    from navigation.agent import answer_question_with_agent, load_context
    from navigation.tools import mem_read_batch, mem_search_name
    from openai import OpenAI
    from store_build.pipeline import process_session

    set_store_root(root)

    # Upstream exposes global paths and allows absolute tool paths. Constrain
    # file operations attributable to its code, including generated titles.
    def audit(event, args):
        if event not in {
            "open",
            "os.mkdir",
            "os.scandir",
            "os.listdir",
            "os.remove",
            "os.rename",
        }:
            return
        frame = sys._getframe(1)
        while frame and frame.f_globals.get("__name__", "").startswith(
            ("pathlib", "os", "glob", "io", "codecs")
        ):
            frame = frame.f_back
        if not frame or not frame.f_code.co_filename.startswith(str(src) + os.sep):
            return
        for path in args[: 2 if event == "os.rename" else 1]:
            if not isinstance(path, (str, bytes, os.PathLike)) or not Path(
                os.fsdecode(path)
            ).resolve().is_relative_to(root):
                raise PermissionError("MemCog access outside the assigned store")

    sys.addaudithook(audit)
    user, assistant = "user", "assistant"
    now = datetime.now(timezone.utc)
    text = req["text"]
    if req["op"] == "search":
        answer = mem_search_name(text)
        if answer.startswith("[No matching pages found]"):
            return []
        if not answer.startswith("Total pages containing search term:"):
            raise RuntimeError("MemCog search failed")
        rows = []
        for score, name in re.findall(
            r"(?m)^(\d+) pts \([^\n]+?\): Filename: ([^\n]+\.md)$", answer
        ):
            path = Path(name)
            if (
                path.is_absolute()
                or ".." in path.parts
                or not path.resolve().is_relative_to(root)
                or not path.is_file()
            ):
                raise ValueError("Invalid MemCog page")
            raw = mem_read_batch([name])[0]
            header = f"[{name}]\n"
            if not raw.startswith(header):
                raise RuntimeError("MemCog page read failed")
            rows.append(dict(id=name, memory=raw[len(header) :], score=int(score)))
        if not rows:
            raise RuntimeError("Unsupported MemCog search response")
        return rows[: req["limit"]]

    client = OpenAI(
        base_url=req["url"], api_key="local-only", timeout=req["timeout"], max_retries=0
    )
    usage = []

    def complete(messages, tools=None, max_tokens=4096, temperature=0.2, model=None):
        options = dict(
            model=req["model"],
            messages=messages,
            temperature=temperature,
            max_tokens=min(max_tokens, req["max_tokens"]),
        )
        if tools:
            options["tools"] = tools
        out = client.chat.completions.create(**options).model_dump(exclude_none=True)
        usage.append(out.get("usage", {}))
        return out

    # The pinned upstream _call_gpt is a TODO that returns {}. Bind only
    # transport, leaving the official prompts, pages, routing and tools intact.
    llm_client._call_gpt = complete
    opts = dict(base_model="gpt", model=req["model"])
    if req["op"] == "add":
        session = dict(
            session_id=req["session"],
            date_time=now.date().isoformat(),
            messages=[
                dict(speaker=m["role"], msg_time=now.isoformat(), text=m["content"])
                for m in text
            ],
        )
        out = process_session(session, user, assistant, **opts)
        if (
            not out
            or not (root / out["sources_path"]).is_file()
            or not (root / out["context_path"]).is_file()
        ):
            raise RuntimeError("MemCog did not finish building the session")
        return dict(results=[out], usage=usage)
    if req["op"] == "answer":
        context, _ = load_context(user, assistant)
        prompt = f"Current Date: {now.date().isoformat()}\nQuestion: {text}\nAnswer:"
        answer, trace = answer_question_with_agent(
            prompt, text, user, assistant, context=context, **opts
        )
        return dict(answer=answer, tools=trace["tools_called"], usage=usage)
    raise ValueError("Unknown MemCog operation")


if __name__ == "__main__":
    with contextlib.redirect_stdout(sys.stderr):
        result = main(json.load(sys.stdin))
    print(json.dumps(result, allow_nan=False))
