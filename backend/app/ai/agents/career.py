"""One bounded agent loop, with common application services for cloud and Codex."""
import json

from pydantic_ai import Agent, Tool
from pydantic_ai.messages import ModelResponse, PartDeltaEvent, PartStartEvent, TextPart, TextPartDelta
from pydantic_ai.run import AgentRunResultEvent
from pydantic_ai.usage import UsageLimits

from app.ai.prompts.career import INSTRUCTIONS
from app.ai.providers.registry import open_model
from app.ai.tools.workspace import CONTRACTS


def tool(name, invoke):
    schema, description = CONTRACTS[name]

    async def call(**values):
        return await invoke(name, values)

    return Tool.from_schema(call, name=name, description=description,
                            json_schema=schema.model_json_schema(), sequential=True)


def usage_for(result):
    responses = [m for m in result.new_messages() if isinstance(m, ModelResponse)]
    try:
        cost = float(sum(m.cost().total_price for m in responses)) if responses else None
    except (ValueError, LookupError, AttributeError, ArithmeticError, TypeError):
        cost = None
    return dict(input_tokens=result.usage.input_tokens, output_tokens=result.usage.output_tokens, cost_usd=cost)


async def run(workspace):
    data = workspace.data
    if data.provider == "codex":
        from app.ai.providers.codex import run_codex
        async for event in run_codex(INSTRUCTIONS, workspace.context, data.model, data.effort, workspace.invoke):
            yield event
        return
    async with open_model(data) as (model, settings):
        agent = Agent(model, instructions=INSTRUCTIONS, tools=[tool(name, workspace.invoke) for name in CONTRACTS],
                      model_settings=settings, retries=1, max_tool_concurrency=1)
        prompt = json.dumps(workspace.context, ensure_ascii=False)
        limits = UsageLimits(request_limit=12, tool_calls_limit=24, total_tokens_limit=250000)
        async with agent.run_stream_events(prompt, usage_limits=limits) as events:
            async for event in events:
                if isinstance(event, PartStartEvent) and isinstance(event.part, TextPart):
                    yield "text", event.part.content
                elif isinstance(event, PartDeltaEvent) and isinstance(event.delta, TextPartDelta):
                    yield "text", event.delta.content_delta
                elif isinstance(event, AgentRunResultEvent):
                    yield "usage", usage_for(event.result)
