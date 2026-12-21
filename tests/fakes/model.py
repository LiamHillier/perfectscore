"""A fake of the model interface: scripted per item, and keeping every request it is sent."""

from collections.abc import Callable, Mapping
from dataclasses import dataclass

from pydantic import BaseModel, ValidationError

from outreach.model import ModelError, ModelReply, ModelRequest, Role, Usage

#: What a scripted answer is: the fields of the role's output, as plain data.
type Answer = Mapping[str, object]

#: Every call the fake answers costs this many tokens and dollars.
FAKE_INPUT_TOKENS = 100
FAKE_OUTPUT_TOKENS = 20
FAKE_COST_USD = 0.25


def fake_model_id(role: Role) -> str:
    """The model the fake says answered for a role."""
    return f"fake-{role}"


@dataclass(frozen=True)
class _Failure:
    """A model error, as an API error gives it: the call was made and cost nothing."""

    message: str


@dataclass(frozen=True)
class _Script:
    answer: Answer | _Failure
    matching: str | None
    #: Done while the call is being answered, as a person acting at that moment would.
    doing: Callable[[], object] | None = None


class FakeModel:
    """Answers each role from what a test scripted, and records every request in ``requests``.

    An answer scripted with ``matching`` is given only to a request whose data blocks contain
    that text, so a test scripts per item (by a Prospect's email address, say). The answer
    scripted last wins when several match, so a test can change its mind. With nothing
    matching, the role's default answer for the output asked for is given if it has one, then
    its default for any output; otherwise the request fails the test. An answer that does not
    validate as the role's output raises ModelError, as the real model's invalid output does;
    ``fail`` scripts a model error outright.
    """

    def __init__(self) -> None:
        self.requests: list[ModelRequest[BaseModel]] = []
        self._scripts: dict[Role, list[_Script]] = {role: [] for role in Role}
        self._defaults: dict[tuple[Role, type[BaseModel] | None], Answer] = {}

    def script(
        self,
        role: Role,
        answer: Answer,
        *,
        matching: str | None = None,
        doing: Callable[[], object] | None = None,
    ) -> None:
        """Answer requests for ``role`` with ``answer``. With ``doing``, call it while the call
        is being answered, before the answer is given: something a person does mid-run."""
        self._scripts[role].append(_Script(answer, matching, doing))

    def fail(self, role: Role, message: str, *, matching: str | None = None) -> None:
        """Raise ModelError with ``message`` for requests to ``role``, as an API error does."""
        self._scripts[role].append(_Script(_Failure(message), matching))

    def by_default(
        self, role: Role, answer: Answer, *, output: type[BaseModel] | None = None
    ) -> None:
        """Answer every request for ``role`` that no script matches with ``answer``.

        With ``output``, only a request asking for that output type, as when one role
        decides about more than one kind of item.
        """
        self._defaults[role, output] = answer

    def requests_for(self, role: Role) -> list[ModelRequest[BaseModel]]:
        return [request for request in self.requests if request.role is role]

    def ask[T: BaseModel](self, request: ModelRequest[T]) -> ModelReply[T]:
        self.requests.append(request)
        data = "\n".join(block.text for block in request.data)
        for script in reversed(self._scripts[request.role]):
            if script.matching is None or script.matching in data:
                if script.doing is not None:
                    script.doing()
                return _reply(request, script.answer)
        # A role's output may be narrowed for the request (to the Facts it may name, say): the
        # default for the output it narrows answers it.
        for output in (*request.output.__mro__, None):
            if (default := self._defaults.get((request.role, output))) is not None:
                return _reply(request, default)
        raise AssertionError(f"nothing scripted for the {request.role} on:\n{request.user}")


def _reply[T: BaseModel](request: ModelRequest[T], answer: Answer | _Failure) -> ModelReply[T]:
    model = fake_model_id(request.role)
    usage = Usage(model, FAKE_INPUT_TOKENS, FAKE_OUTPUT_TOKENS, FAKE_COST_USD)
    if isinstance(answer, _Failure):
        raise ModelError(answer.message, usage=Usage(model, 0, 0, 0.0))
    try:
        output = request.output.model_validate(answer)
    except ValidationError as error:
        raise ModelError(f"the {request.role}'s output is invalid: {error}", usage=usage) from None
    return ModelReply(output=output, usage=usage)
