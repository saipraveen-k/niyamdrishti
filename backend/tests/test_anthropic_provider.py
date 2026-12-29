"""The Claude provider, against canned API replies (no network)."""

import json

import httpx2
import pytest
from anthropic import AsyncAnthropic

from app.ai.providers.anthropic_provider import AnthropicProvider
from app.ai.schemas.extraction import ExtractedSchemeRules
from app.core.config import settings

THINKING = {"type": "thinking", "thinking": "", "signature": "sig"}


@pytest.fixture
def claude(monkeypatch):
    """A provider whose next reply is set by the test, and which records the request."""
    monkeypatch.setattr(settings, "anthropic_api_key", "test-key")
    provider = AnthropicProvider()
    state = {}

    def reply(request):
        state["sent"] = json.loads(request.content)
        return httpx2.Response(
            200,
            json={
                "id": "msg_1",
                "type": "message",
                "role": "assistant",
                "model": "claude-test",
                "content": state["content"],
                "stop_reason": state["stop_reason"],
                "stop_sequence": None,
                "usage": {"input_tokens": 1, "output_tokens": 1},
            },
        )

    provider.client = AsyncAnthropic(
        api_key="test-key",
        http_client=httpx2.AsyncClient(transport=httpx2.MockTransport(reply)),
    )
    return provider, state


async def test_chat_skips_thinking_and_sends_no_temperature(claude):
    provider, state = claude
    state.update(content=[THINKING, {"type": "text", "text": "Namaste"}], stop_reason="end_turn")
    assert await provider.chat([{"role": "user", "content": "Hi"}], "Be kind") == "Namaste"
    assert "temperature" not in state["sent"]


async def test_extraction_sends_nested_schema_and_validates(claude):
    provider, state = claude
    rule = {
        "rule_category": "income",
        "rule_key": "annual_family_income",
        "condition": {"operator": "lte", "value": 250000, "unit": "inr"},
    }
    state.update(
        content=[
            THINKING,
            {
                "type": "tool_use",
                "id": "toolu_1",
                "name": "extract_data",
                "input": {"scheme_name": "Merit Scholarship", "rules": [rule]},
            },
        ],
        stop_reason="tool_use",
    )
    result = await provider.extract_structured("text", ExtractedSchemeRules, "Extract the rules")
    assert result.rules[0].condition.value == 250000
    assert "ConditionValue" in state["sent"]["tools"][0]["input_schema"]["$defs"]
    assert state["sent"]["tool_choice"] == {"type": "auto"}


@pytest.mark.parametrize("stop_reason", ["refusal", "max_tokens"])
async def test_unfinished_replies_are_errors(claude, stop_reason):
    provider, state = claude
    state.update(content=[{"type": "text", "text": "Partial"}], stop_reason=stop_reason)
    with pytest.raises(ValueError, match=stop_reason):
        await provider.chat([{"role": "user", "content": "Hi"}], "Be kind")
    with pytest.raises(ValueError, match=stop_reason):
        await provider.extract_structured("text", ExtractedSchemeRules, "Extract the rules")
