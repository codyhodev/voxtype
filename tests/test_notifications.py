# mypy: disable-error-code="name-defined,valid-type"
# ruff: noqa: F821, F722
import asyncio
import shutil
import subprocess
import threading
from collections.abc import Callable, Iterator

import pytest
from dbus_next.aio.message_bus import MessageBus
from dbus_next.service import ServiceInterface, method

from voxtype.notifications import FreedesktopNotifier


@pytest.fixture
def session_bus_address() -> Iterator[str]:
    dbus_daemon = shutil.which("dbus-daemon")
    if dbus_daemon is None:
        pytest.skip("需要 dbus-daemon 提供私有 session bus")
    process = subprocess.Popen(
        [dbus_daemon, "--session", "--nofork", "--print-address"],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
    )
    assert process.stdout is not None
    address = process.stdout.readline().strip()
    try:
        yield address
    finally:
        process.terminate()
        process.wait(timeout=5)


class FakeNotificationsService(ServiceInterface):
    def __init__(self, calls: list[dict[str, object]]) -> None:
        super().__init__("org.freedesktop.Notifications")
        self._calls = calls

    @method()  # type: ignore[untyped-decorator]
    def Notify(
        self,
        app_name: "s",
        replaces_id: "u",
        app_icon: "s",
        summary: "s",
        body: "s",
        actions: "as",
        hints: "a{sv}",
        expire_timeout: "i",
    ) -> "u":
        self._calls.append(
            {
                "app_name": app_name,
                "replaces_id": replaces_id,
                "app_icon": app_icon,
                "summary": summary,
                "body": body,
                "actions": actions,
                "hints": hints,
                "expire_timeout": expire_timeout,
            }
        )
        return 1


def _start_fake_notification_service(
    address: str,
) -> tuple[list[dict[str, object]], Callable[[], None], threading.Thread, list[BaseException]]:
    calls: list[dict[str, object]] = []
    ready = threading.Event()
    stop = threading.Event()
    errors: list[BaseException] = []

    def run() -> None:
        async def scenario() -> None:
            bus = await MessageBus(bus_address=address).connect()
            bus.export("/org/freedesktop/Notifications", FakeNotificationsService(calls))
            await bus.request_name("org.freedesktop.Notifications")
            ready.set()
            try:
                while not stop.is_set():
                    await asyncio.sleep(0.01)
            finally:
                bus.disconnect()  # type: ignore[no-untyped-call]

        try:
            asyncio.run(scenario())
        except BaseException as exc:
            errors.append(exc)
            ready.set()

    thread = threading.Thread(target=run, daemon=True)
    thread.start()
    assert ready.wait(5)
    return calls, stop.set, thread, errors


def test_freedesktop_notifier_sends_error_message_via_notifications_service(
    session_bus_address: str,
) -> None:
    calls, stop, thread, errors = _start_fake_notification_service(session_bus_address)
    try:
        FreedesktopNotifier(bus_address=session_bus_address).notify("转写失败：模型返回错误")
        for _ in range(100):
            if calls:
                break
            threading.Event().wait(0.01)
    finally:
        stop()
        thread.join(timeout=5)

    assert not errors
    assert calls == [
        {
            "app_name": "voxtype",
            "replaces_id": 0,
            "app_icon": "",
            "summary": "voxtype",
            "body": "转写失败：模型返回错误",
            "actions": [],
            "hints": {},
            "expire_timeout": -1,
        }
    ]


def test_freedesktop_notifier_raises_when_notification_service_is_missing(
    session_bus_address: str,
) -> None:
    with pytest.raises(RuntimeError):
        FreedesktopNotifier(bus_address=session_bus_address, timeout=1.0).notify("转写失败")


def test_freedesktop_notifier_timeout_covers_connection_phase(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    disconnected = False

    class HangingBus:
        def __init__(self, *args: object, **kwargs: object) -> None:
            pass

        async def connect(self) -> None:
            await asyncio.Event().wait()

        def disconnect(self) -> None:
            nonlocal disconnected
            disconnected = True

    monkeypatch.setattr("voxtype.notifications.MessageBus", HangingBus)

    with pytest.raises(RuntimeError, match="超时"):
        FreedesktopNotifier(timeout=0.05).notify("转写失败")

    assert disconnected is True
