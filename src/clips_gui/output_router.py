"""CLIPS router that forwards engine output to a Python callback."""

from __future__ import annotations

from collections.abc import Callable

import clips

# Called as callback(device_name, message) for every chunk of output.
OutputCallback = Callable[[str, str], None]


class OutputRouter(clips.Router):
    """A CLIPS router capturing the standard output devices.

    CLIPS asks :meth:`query` which logical device names this router handles
    and calls :meth:`write` whenever output is sent to one of them.
    """

    def __init__(
        self,
        callback: OutputCallback | None = None,
        name: str = "gui",
        priority: int = 10,
    ) -> None:
        super().__init__(name, priority)
        self._callback = callback

    def query(self, name: str) -> bool:
        return name in ("stdout", "stderr")

    def write(self, name: str, message: str) -> None:
        if self._callback is not None:
            self._callback(name, message)
