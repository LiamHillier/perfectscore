"""A fake of the model interface: scripted per item, and keeping every request it is sent."""

from collections.abc import Mapping
from dataclasses import dataclass

from pydantic import BaseModel, ValidationError

from outreach.model import ModelError, ModelReply, ModelRequest, Role, Usage

#: What a scripted answer is: the fields of the role's output, as plain data.
type Answer = Mapping[str, object]

#: Every call the fake answers is reported as this.
FAKE_USAGE = Usage(model="fake", input_tokens=100, output_tokens=20)


@dataclass(frozen=True)
class _Script:
    answer: Answer
    matching: str | None


class FakeModel:
    """Answers each role from what a test scripted, and records every request in ``requests``.

    An answer scripted with ``matching`` is given only to a request whose data blocks contain
    that text, so a test scripts per item (by a Prospect's email address, say). The answer
    scripted last wins when several match, so a test can change its mind. With nothing
    matching, the role's default answer for the output asked for is given if it has one, then
    its default for any output; otherwise the request fails the test. An answer that does not
    validate as the role's output raises ModelError, as the real model's invalid output does.
    """

    def __init__(self) -> None:
        self.requests: list[ModelRequest[BaseModel]] = []
        self._scripts: dict[Role, list[_Script]] = {role: [] for role in Role}
        self._defaults: dict[tuple[Role, type[BaseModel] | None], Answer] = {}

    def script(self, role: Role, answer: Answer, *, matching: str | None = None) -> None:
        self._scripts[role].append(_Script(answer, matching))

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
                return _reply(request, script.answer)
        for output in (request.output, None):
            if (default := self._defaults.get((request.role, output))) is not None:
                return _reply(request, default)
        raise AssertionError(f"nothing scripted for the {request.role} on:\n{request.user}")


def _reply[T: BaseModel](request: ModelRequest[T], answer: Answer) -> ModelReply[T]:
    try:
        output = request.output.model_validate(answer)
    except ValidationError as error:
        raise ModelError(f"the {request.role}'s output is invalid: {error}") from None
    return ModelReply(output=output, usage=FAKE_USAGE)
