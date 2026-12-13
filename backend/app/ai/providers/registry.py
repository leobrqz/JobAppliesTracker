"""Each run uses the selected account only, with no invisible retries."""
from contextlib import asynccontextmanager

@asynccontextmanager
async def open_model(question):
    # Imported lazily so structured one-shot services can share this registry.
    from app.services.resume_ai import selection

    key, model = selection(question.provider, question.model, question.effort)
    settings = {"max_tokens": 16000, "timeout": 120}
    if question.provider == "openai":
        from openai import AsyncOpenAI
        from pydantic_ai.models.openai import OpenAIResponsesModel
        from pydantic_ai.providers.openai import OpenAIProvider

        settings["openai_store"] = False
        if question.effort:
            settings["openai_reasoning_effort"] = question.effort
        async with AsyncOpenAI(api_key=key, max_retries=0, timeout=120,
                               base_url="https://api.openai.com/v1") as client:
            yield OpenAIResponsesModel(model, provider=OpenAIProvider(openai_client=client)), settings
    else:
        from anthropic import AsyncAnthropic
        from pydantic_ai.models.anthropic import AnthropicModel
        from pydantic_ai.providers.anthropic import AnthropicProvider

        if question.effort:
            settings["anthropic_effort"] = question.effort
        async with AsyncAnthropic(api_key=key, max_retries=0, timeout=120,
                                  base_url="https://api.anthropic.com") as client:
            yield AnthropicModel(model, provider=AnthropicProvider(anthropic_client=client)), settings
