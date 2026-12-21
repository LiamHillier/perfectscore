"""The real model: the Anthropic API behind the model interface, set up only from the environment
file. Here the API is a stand-in on the HTTP transport, so nothing leaves the machine."""

import json
from pathlib import Path
from typing import Any, Literal

import httpx2
import pytest
from pydantic import BaseModel, ConfigDict

from outreach import SettingsError, read_settings
from outreach.model import (
    AnthropicModel,
    DataBlock,
    ModelError,
    ModelRequest,
    Role,
    Usage,
)

API_KEY = "sk-test-not-a-real-key"

ENV_FILE = f"""\
# A comment, and a blank line, are allowed.

ANTHROPIC_API_KEY={API_KEY}
DECIDER_MODEL=test-decider-model
DECIDER_INPUT_USD_PER_MTOK=0.10
DECIDER_OUTPUT_USD_PER_MTOK=0.50
WRITER_MODEL=test-writer-model
WRITER_INPUT_USD_PER_MTOK=2.00
WRITER_OUTPUT_USD_PER_MTOK=10.00
REVIEWER_MODEL=test-reviewer-model
REVIEWER_INPUT_USD_PER_MTOK=3
REVIEWER_OUTPUT_USD_PER_MTOK=15
"""


class Verdict(BaseModel):
    model_config = ConfigDict(extra="forbid")

    verdict: Literal["yes", "no"]
    reason: str


class StandInAPI:
    """Answers every request with one response, and keeps the headers and body of each request
    as it arrives (the SDK clears the credentials from a request once it is answered)."""

    def __init__(self, status: int, body: dict[str, Any]) -> None:
        self.status = status
        self.body = body
        self.requests: list[tuple[dict[str, str], dict[str, Any]]] = []

    def handle(self, request: httpx2.Request) -> httpx2.Response:
        self.requests.append((dict(request.headers), json.loads(request.content)))
        return httpx2.Response(self.status, json=self.body)

    def sent(self) -> dict[str, Any]:
        """The body of the one request sent."""
        [(_, body)] = self.requests
        return body


def message(
    text: str | None,
    *,
    model: str = "test-decider-model",
    stop_reason: str = "end_turn",
    input_tokens: int = 1_000_000,
    output_tokens: int = 200_000,
) -> dict[str, Any]:
    """A Messages API response."""
    return {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "model": model,
        "content": [] if text is None else [{"type": "text", "text": text}],
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "usage": {"input_tokens": input_tokens, "output_tokens": output_tokens},
    }


def api_error(status: int, kind: str, text: str) -> dict[str, Any]:
    return {"type": "error", "error": {"type": kind, "message": text}}


@pytest.fixture
def env_file(tmp_path: Path) -> Path:
    path = tmp_path / ".env"
    path.write_text(ENV_FILE, encoding="utf-8")
    return path


def real_model(env_file: Path, api: StandInAPI) -> AnthropicModel:
    return AnthropicModel(
        read_settings(env_file).model(), transport=httpx2.MockTransport(api.handle)
    )


def question(role: Role = Role.DECIDER) -> ModelRequest[Verdict]:
    return ModelRequest(
        role=role,
        instructions="Decide whether the business fits.",
        data=(DataBlock("prospect", "Gold Coast Prestige Cars"),),
        output=Verdict,
    )


def test_it_asks_the_roles_model_for_structured_output_and_reports_tokens_and_cost(
    env_file: Path,
) -> None:
    api = StandInAPI(200, message('{"verdict": "yes", "reason": "A car dealer"}', model="w-1"))
    request = question(Role.WRITER)

    reply = real_model(env_file, api).ask(request)

    sent = api.sent()
    assert reply.output == Verdict(verdict="yes", reason="A car dealer")
    assert (reply.usage.model, reply.usage.input_tokens, reply.usage.output_tokens) == (
        "w-1",
        1_000_000,
        200_000,
    )
    # 1,000,000 tokens in at $2.00 a million, and 200,000 out at $10.00 a million.
    assert reply.usage.cost_usd == pytest.approx(4.0)
    assert sent["model"] == "test-writer-model"
    assert sent["system"] == request.system
    assert sent["messages"] == [{"role": "user", "content": request.user}]
    assert sent["output_config"]["format"]["type"] == "json_schema"
    assert set(sent["output_config"]["format"]["schema"]["properties"]) == {"verdict", "reason"}
    assert api.requests[0][0]["authorization"] == f"Bearer {API_KEY}"


def test_each_role_is_priced_at_its_own_rates(env_file: Path) -> None:
    api = StandInAPI(200, message('{"verdict": "no", "reason": "-"}'))

    reply = real_model(env_file, api).ask(question(Role.DECIDER))

    # 1,000,000 tokens in at $0.10 a million, and 200,000 out at $0.50 a million.
    assert reply.usage.cost_usd == pytest.approx(0.2)
    assert api.sent()["model"] == "test-decider-model"


def test_a_refusal_is_a_model_error_that_still_reports_its_tokens(env_file: Path) -> None:
    api = StandInAPI(200, message(None, stop_reason="refusal", input_tokens=50, output_tokens=0))

    with pytest.raises(ModelError, match="the Decider gave no usable answer: it refused") as error:
        real_model(env_file, api).ask(question())

    usage = error.value.usage
    assert usage is not None
    assert (usage.model, usage.input_tokens, usage.output_tokens) == ("test-decider-model", 50, 0)
    assert usage.cost_usd == pytest.approx(0.000005)  # 50 tokens in at $0.10 a million


def test_an_answer_cut_off_at_the_token_limit_is_a_model_error(env_file: Path) -> None:
    api = StandInAPI(200, message(None, stop_reason="max_tokens"))

    with pytest.raises(ModelError, match="cut off at the token limit"):
        real_model(env_file, api).ask(question())


def test_an_answer_that_does_not_validate_is_a_model_error(env_file: Path) -> None:
    api = StandInAPI(200, message('{"verdict": "maybe", "reason": "Unsure"}'))

    with pytest.raises(ModelError, match=r"the Decider gave no usable answer: .*verdict") as error:
        real_model(env_file, api).ask(question())

    assert error.value.usage is not None
    assert error.value.usage.model == "test-decider-model"


@pytest.mark.parametrize(
    ("status", "kind", "says"),
    [
        (401, "authentication_error", "the API key was refused"),
        (404, "not_found_error", "model 'test-writer-model' was not found"),
        (400, "invalid_request_error", "the API answered 400"),
    ],
)
def test_an_api_error_is_a_model_error_naming_the_role_and_never_the_key(
    env_file: Path, status: int, kind: str, says: str
) -> None:
    api = StandInAPI(status, api_error(status, kind, "Something went wrong"))

    with pytest.raises(ModelError) as error:
        real_model(env_file, api).ask(question(Role.WRITER))

    assert str(error.value).startswith("the Writer gave no usable answer: ")
    assert says in str(error.value)
    assert API_KEY not in str(error.value)
    assert error.value.usage == Usage("test-writer-model", 0, 0, 0.0)


def test_settings_come_only_from_the_environment_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(line for line in ENV_FILE.splitlines() if not line.startswith("WRITER_")),
        encoding="utf-8",
    )
    monkeypatch.setenv("WRITER_MODEL", "from-the-process-environment")

    with pytest.raises(SettingsError) as error:
        read_settings(env_file).model()

    assert error.value.path == env_file
    assert error.value.cause == (
        "no value for WRITER_MODEL, WRITER_INPUT_USD_PER_MTOK, WRITER_OUTPUT_USD_PER_MTOK"
    )


def test_a_missing_environment_file_is_named(tmp_path: Path) -> None:
    with pytest.raises(SettingsError) as error:
        read_settings(tmp_path / ".env").model()

    assert error.value.path == tmp_path / ".env"
    assert "file is missing" in error.value.cause


def test_a_price_that_is_not_a_number_is_named_and_the_key_never_shown(env_file: Path) -> None:
    env_file.write_text(
        ENV_FILE.replace("DECIDER_INPUT_USD_PER_MTOK=0.10", "DECIDER_INPUT_USD_PER_MTOK=cheap"),
        encoding="utf-8",
    )

    with pytest.raises(SettingsError) as error:
        read_settings(env_file).model()

    assert error.value.cause == (
        "DECIDER_INPUT_USD_PER_MTOK is not a price in US dollars per million tokens"
    )
    assert API_KEY not in str(error.value)


def test_the_settings_never_show_the_key(env_file: Path) -> None:
    settings = read_settings(env_file).model()

    assert API_KEY not in repr(settings)
    assert API_KEY not in str(settings)


BRIEF_READER_SETTINGS = """
BRIEF_READER_MODEL=test-brief-reader-model
BRIEF_READER_INPUT_USD_PER_MTOK=3
BRIEF_READER_OUTPUT_USD_PER_MTOK=15
"""


def test_the_brief_reader_asks_its_own_model_at_its_own_prices(env_file: Path) -> None:
    env_file.write_text(ENV_FILE + BRIEF_READER_SETTINGS, encoding="utf-8")
    api = StandInAPI(200, message('{"verdict": "yes", "reason": "-"}', model="b-1"))
    settings = read_settings(env_file).model((Role.BRIEF_READER,))

    reply = AnthropicModel(settings, transport=httpx2.MockTransport(api.handle)).ask(
        question(Role.BRIEF_READER)
    )

    assert api.sent()["model"] == "test-brief-reader-model"
    # 1,000,000 tokens in at $3 a million, and 200,000 out at $15 a million.
    assert (reply.usage.model, reply.usage.input_tokens, reply.usage.output_tokens) == (
        "b-1",
        1_000_000,
        200_000,
    )
    assert reply.usage.cost_usd == pytest.approx(6.0)


def test_a_run_needs_no_brief_reader_settings_and_the_brief_reader_needs_no_run_settings(
    env_file: Path,
) -> None:
    only_the_brief_reader = f"ANTHROPIC_API_KEY={API_KEY}\n{BRIEF_READER_SETTINGS}"

    read_settings(env_file).model()
    env_file.write_text(only_the_brief_reader, encoding="utf-8")
    read_settings(env_file).model((Role.BRIEF_READER,))


def test_a_missing_brief_reader_setting_is_named(env_file: Path) -> None:
    with pytest.raises(SettingsError) as error:
        read_settings(env_file).model((Role.BRIEF_READER,))

    assert error.value.cause == (
        "no value for BRIEF_READER_MODEL, BRIEF_READER_INPUT_USD_PER_MTOK, "
        "BRIEF_READER_OUTPUT_USD_PER_MTOK"
    )
