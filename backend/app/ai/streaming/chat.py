"""Only stream public text, progress and validated outcomes. Tool arguments stay server-side."""
import asyncio
from contextlib import suppress
from uuid import uuid4

from fastapi import HTTPException
from fastapi.encoders import jsonable_encoder
from pydantic import BaseModel, Field

from app.ai.prompts.career import VERSION
from app.services import assistant


class ChatMessage(BaseModel):
    role: str
    parts: list[dict] = Field(max_length=100)


class ChatRequest(assistant.Question):
    question: str = ""
    messages: list[ChatMessage] = Field(default_factory=list, max_length=100)
    id: str | None = None
    messageId: str | None = None
    trigger: str | None = None

    def latest(self):
        text = self.question
        if self.messages:
            last = self.messages[-1]
            if last.role != "user":
                raise HTTPException(422, "A user message is required.")
            text = "".join(p["text"] for p in last.parts if p.get("type") == "text"
                           and isinstance(p.get("text"), str))
        if not 0 < len(text.strip()) <= 12000:
            raise HTTPException(422, "Write a message up to 12,000 characters.")
        values = self.model_dump(include=set(assistant.Question.model_fields))
        return assistant.Question.model_validate({**values, "question": text})


async def process(db, data, emit):
    from app.ai.agents import career
    from app.ai.tools.workspace import Workspace

    session = Workspace(db, data, emit)
    text = []
    size = 0
    async with asyncio.timeout(300):
        async for kind, value in career.run(session):
            if kind == "text" and value:
                size += len(value)
                if size > 40000:
                    raise HTTPException(422, "Reply too long. Try a narrower question.")
                text.append(value)
                emit(kind, value)
            elif kind == "usage":
                session.extra["usage"] = value
                emit(kind, value)
    answer = "".join(text).strip()
    if not answer and not session.proposals:
        raise HTTPException(502, "The provider returned an empty reply.")
    session.extra.update(prompt_version=VERSION, effort=data.effort)
    rows = assistant.append_turns(db, data, session.thread, session.last, session.references, answer,
                                  session.proposals, session.extra)
    for row in rows:
        db.refresh(row)
    return {"thread": session.thread, "turns": jsonable_encoder(rows)}


def sse(chunk):
    return f"data: {chunk.encode(sdk_version=6)}\n\n"


async def stream(db, data):
    from pydantic_ai.ui.vercel_ai import response_types as ui

    queue = asyncio.Queue()
    loop = asyncio.get_running_loop()

    def emit(name, payload):
        loop.call_soon_threadsafe(queue.put_nowait, (name, payload))

    async def producer():
        try:
            result = await process(db, data, emit)
            emit("turns", result)
        except HTTPException as exc:
            emit("error", exc.detail if isinstance(exc.detail, str) else "Review the selected context.")
        except TimeoutError:
            emit("error", "The provider took too long. Try a shorter request.")
        except Exception:
            # Upstream errors can include request bodies and credentials.
            emit("error", "The assistant could not finish. Check the model and provider settings.")
        finally:
            emit("end", None)

    task = asyncio.create_task(producer())
    key = uuid4().hex
    started = False
    try:
        yield sse(ui.StartChunk(message_id=key))
        yield sse(ui.StartStepChunk())
        while True:
            try:
                name, payload = await asyncio.wait_for(queue.get(), 15)
            except TimeoutError:
                yield ": keep-alive\n\n"
                continue
            if name == "text":
                if not started:
                    started = True
                    yield sse(ui.TextStartChunk(id=key))
                yield sse(ui.TextDeltaChunk(id=key, delta=payload))
            elif name == "error":
                yield sse(ui.ErrorChunk(error_text=payload))
                break
            elif name == "end":
                if started:
                    yield sse(ui.TextEndChunk(id=key))
                yield sse(ui.FinishStepChunk())
                yield sse(ui.FinishChunk(finish_reason="stop"))
                break
            else:
                yield sse(ui.DataChunk(type=f"data-{name}", data=payload))
        yield sse(ui.DoneChunk())
    finally:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
