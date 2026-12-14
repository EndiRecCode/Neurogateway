import asyncio
import json
import os
import time
from contextlib import aclosing

import httpx
from fastapi import HTTPException
from fastapi.responses import JSONResponse, StreamingResponse


def registry():
    return {
        "groq": ("https://api.groq.com/openai/v1", "llama-3.3-70b-versatile"),
        "fireworks": (
            "https://api.fireworks.ai/inference/v1",
            "accounts/fireworks/models/llama-v3p3-70b-instruct",
        ),
        "openrouter": ("https://openrouter.ai/api/v1", "openai/gpt-4o-mini"),
        "ollama": (
            os.getenv("OLLAMA_URL", "http://127.0.0.1:11434/v1").rstrip("/"),
            "qwen2.5:0.5b",
        ),
    }


def routes(db):
    return [p for p in db.providers() if p["enabled"] and p["configured"]]


def context(db, chat):
    messages = [m.model_dump() for m in chat.messages]
    if not chat.character:
        if chat.session:
            raise HTTPException(400, "Session requires a character")
        return messages, 0
    persona = next((c for c in db.characters() if c["id"] == chat.character), None)
    if not persona:
        raise HTTPException(404, "Unknown character")
    turns = persona["turns"] if chat.session else 0
    system = "\n".join(
        filter(
            None,
            [
                f"You are {persona['name']}.",
                persona["personality"],
                persona["prompt"],
                persona["memory"],
            ],
        )
    )
    prefix = [dict(role="system", content=system)]
    if turns:
        if len(messages) != 1 or messages[0]["role"] != "user":
            raise HTTPException(400, "Send one user message with session memory")
        for r in reversed(
            db.query(
                "SELECT question,answer FROM history WHERE character=? AND session=? ORDER BY id DESC LIMIT ?",
                chat.character,
                chat.session,
                turns,
            )
        ):
            prefix.extend(
                [
                    dict(role="user", content=r["question"]),
                    dict(role="assistant", content=r["answer"]),
                ]
            )
    return prefix + messages, turns


def usage(data):
    u = data.get("usage")
    if isinstance(u, dict):
        values = [u.get(k) for k in ("prompt_tokens", "completion_tokens")]
        if all(type(v) is int and 0 <= v < 10**9 for v in values):
            return (*values, 1)
    return 0, 0, 0


async def events(client, url, headers, body):
    async with client.stream("POST", url, headers=headers, json=body) as response:
        response.raise_for_status()
        pending = []
        started = False
        async for line in response.aiter_lines():
            if not line.startswith("data:"):
                continue
            raw = line[5:].strip()
            if raw == "[DONE]":
                if not started:
                    raise ValueError()
                return
            data = json.loads(raw)
            if "error" in data:
                raise ValueError()
            choices = data["choices"]
            part = choices[0] if choices else {}
            content = part.get("delta", {}).get("content") or ""
            if not isinstance(content, str):
                raise ValueError()
            if not started and not content and not part.get("finish_reason"):
                pending.append(data)
                if len(pending) > 32:
                    raise ValueError()
                continue
            started = True
            yield [*pending, data], content
            pending = []
        raise ValueError("Incomplete stream")


failures = (
    httpx.HTTPError,
    ValueError,
    TypeError,
    KeyError,
    IndexError,
    AttributeError,
    TimeoutError,
)


async def complete(app, chat):
    db = app.state.db
    client = app.state.client
    candidates = routes(db)
    if chat.model != "auto":
        candidates = [p for p in candidates if chat.model in (p["name"], p["model"])]
        if not candidates:
            raise HTTPException(404, "Unknown or disabled model")
        candidates = candidates[:1]
    if not candidates:
        raise HTTPException(503, "Enable a provider first")
    messages, turns = context(db, chat)
    revision = db.revisions.get(chat.character, 0)
    body = chat.model_dump(
        exclude_none=True, exclude={"character", "session", "messages"}
    )
    body["messages"] = messages
    body.pop("stream_options", None)
    if chat.stream:
        body["stream_options"] = {"include_usage": True}
    started = time.monotonic()

    def record(status, answer="", counts=(0, 0, 0)):
        i, o, measured = counts
        cost = (p["input_price"] * i + p["output_price"] * o) / 1e6
        db.query(
            "INSERT INTO requests VALUES(?,?,?,?,?,?,?,?,?,?)",
            int(time.time()),
            p["name"],
            p["model"],
            status,
            int((time.monotonic() - started) * 1000),
            i,
            o,
            cost,
            attempt,
            measured,
        )
        if status == 200 and turns:
            db.remember(
                chat.character,
                chat.session,
                messages[-1]["content"],
                answer,
                turns,
                revision,
            )

    for attempt, p in enumerate(candidates, 1):
        name = p["name"]
        url = app.state.registry[name][0] + "/chat/completions"
        key = db.secret(name)
        headers = {"Authorization": "Bearer " + key} if key else {}
        meta = {"X-Neuro-Provider": name, "X-Neuro-Attempts": str(attempt)}
        body["model"] = p["model"]
        try:
            async with asyncio.timeout(90):
                if not chat.stream:
                    response = await client.post(url, headers=headers, json=body)
                    response.raise_for_status()
                    data = response.json()
                    answer = data["choices"][0]["message"]["content"]
                    if not isinstance(answer, str):
                        raise ValueError()
                    result = JSONResponse(data, headers=meta)
                    record(200, answer, usage(data))
                    return result
                source = events(client, url, headers, body)
                first = await anext(source)
        except failures:
            continue

        async def stream(source=source, first=first):
            counts = (0, 0, 0)
            answer = []
            status = 499
            try:
                async with aclosing(source):
                    batch = first
                    while batch:
                        frames, content = batch
                        answer.append(content)
                        for frame in frames:
                            if isinstance(frame.get("x_groq"), dict) and frame[
                                "x_groq"
                            ].get("usage"):
                                frame["usage"] = frame["x_groq"].pop("usage")
                            if frame.get("usage"):
                                counts = usage(frame)
                                if not (
                                    chat.stream_options
                                    and chat.stream_options.include_usage
                                ):
                                    frame.pop("usage")
                                    if not frame["choices"]:
                                        continue
                            yield f"data: {json.dumps(frame)}\n\n"
                        batch = await anext(source, None)
                status = 200
            except failures:
                status = 502
                yield 'data: {"error":{"message":"Stream interrupted","type":"upstream_error"}}\n\n'
            finally:
                record(status, "".join(answer), counts)
            yield "data: [DONE]\n\n"

        return StreamingResponse(
            stream(),
            media_type="text/event-stream",
            headers={**meta, "Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )
    record(502)
    raise HTTPException(
        502, "All selected providers failed. Check credentials, model and availability."
    )
