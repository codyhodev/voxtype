from collections.abc import Callable

from voxtype.dictation import DictationState, StateListener


class FakeDictationService:
    def __init__(self) -> None:
        self.toggle_count = 0
        self.quit_count = 0

    @property
    def state(self) -> DictationState:
        return DictationState.IDLE

    def add_state_listener(self, listener: StateListener) -> Callable[[], None]:
        return lambda: None

    async def toggle(self) -> None:
        self.toggle_count += 1

    async def quit(self) -> None:
        self.quit_count += 1
