"""For a test that acts while a run is going: a model that holds the run at its first call, and a
call made on another thread."""

import threading
from collections.abc import Callable

from pydantic import BaseModel

from outreach.model import Model, ModelReply, ModelRequest

#: How long a test waits for the other thread before it fails, in seconds.
PATIENCE = 30.0


class HeldModel:
    """Passes every request on to ``model``, but holds each one until the test lets go, so the run
    asking it is still going while the test acts."""

    def __init__(self, model: Model) -> None:
        self._model = model
        self._asked = threading.Event()
        self._go = threading.Event()

    def ask[T: BaseModel](self, request: ModelRequest[T]) -> ModelReply[T]:
        self._asked.set()
        if not self._go.wait(PATIENCE):
            raise AssertionError("the test never let the run go on")
        return self._model.ask(request)

    def wait_until_asked(self) -> None:
        """Return once a run has asked: it is going, and held."""
        if not self._asked.wait(PATIENCE):
            raise AssertionError("no run asked the model")

    def let_go(self) -> None:
        self._go.set()


class Running[T]:
    """``call`` made on another thread, started at once."""

    def __init__(self, call: Callable[[], T]) -> None:
        self._call = call
        self._value: T | None = None
        self._error: BaseException | None = None
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self) -> None:
        try:
            self._value = self._call()
        except BaseException as error:  # handed to the test thread by result()
            self._error = error

    def result(self) -> T:
        """What the call returned, once it has; what it raised is raised here."""
        self._thread.join(PATIENCE)
        if self._thread.is_alive():
            raise AssertionError("the call never ended")
        if self._error is not None:
            raise self._error
        assert self._value is not None
        return self._value
