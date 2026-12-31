import asyncio
import shutil
import subprocess
from collections.abc import Iterator

import pytest
from dbus_next.aio.message_bus import MessageBus

from tests.fakes import FakeDictationService
from voxtype.dbus_daemon import (
    DBUS_INTERFACE,
    DBUS_OBJECT_PATH,
    DBUS_SERVICE_NAME,
    VoxtypeInterface,
    run_daemon,
    send_toggle,
)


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


async def _wait_for_toggle_count(service: FakeDictationService, expected: int) -> None:
    for _ in range(50):
        if service.toggle_count == expected:
            return
        await asyncio.sleep(0.01)
    raise AssertionError(f"toggle_count 期望 {expected}，实际 {service.toggle_count}")


def test_send_toggle_calls_daemon_toggle_method_on_session_bus(session_bus_address: str) -> None:
    service = FakeDictationService()

    async def scenario() -> None:
        bus = await MessageBus(bus_address=session_bus_address).connect()
        bus.export(DBUS_OBJECT_PATH, VoxtypeInterface(service))
        await bus.request_name(DBUS_SERVICE_NAME)
        try:
            await send_toggle(bus_address=session_bus_address)
            await _wait_for_toggle_count(service, 1)
        finally:
            bus.disconnect()  # type: ignore[no-untyped-call]

    asyncio.run(scenario())

    assert service.toggle_count == 1


def test_send_toggle_raises_when_daemon_is_not_running(session_bus_address: str) -> None:
    with pytest.raises(RuntimeError):
        asyncio.run(send_toggle(bus_address=session_bus_address))


def test_run_daemon_serves_toggle_until_stop_event(session_bus_address: str) -> None:
    service = FakeDictationService()

    async def scenario() -> None:
        stop_event = asyncio.Event()
        daemon_task = asyncio.create_task(
            run_daemon(service, bus_address=session_bus_address, stop_event=stop_event)
        )
        try:
            for _ in range(50):
                try:
                    await send_toggle(bus_address=session_bus_address)
                    break
                except RuntimeError:
                    await asyncio.sleep(0.02)
            else:
                raise AssertionError("daemon 未在 session bus 上注册")
            await _wait_for_toggle_count(service, 1)
            stop_event.set()
            await asyncio.wait_for(daemon_task, timeout=5)
        finally:
            if not daemon_task.done():
                daemon_task.cancel()
                await asyncio.gather(daemon_task, return_exceptions=True)

    asyncio.run(scenario())

    assert service.toggle_count == 1
    assert service.quit_count == 1


def test_run_daemon_rejects_toggle_after_shutdown_begins(session_bus_address: str) -> None:
    class BlockingQuitService(FakeDictationService):
        def __init__(self) -> None:
            super().__init__()
            self.quit_started = asyncio.Event()
            self.quit_release = asyncio.Event()

        async def quit(self) -> None:
            await super().quit()
            self.quit_started.set()
            await self.quit_release.wait()

    async def scenario() -> None:
        service = BlockingQuitService()
        stop_event = asyncio.Event()
        daemon_task = asyncio.create_task(
            run_daemon(service, bus_address=session_bus_address, stop_event=stop_event)
        )
        try:
            for _ in range(50):
                try:
                    await send_toggle(bus_address=session_bus_address)
                    break
                except RuntimeError:
                    await asyncio.sleep(0.02)
            else:
                raise AssertionError("daemon 未在 session bus 上注册")
            await _wait_for_toggle_count(service, 1)

            stop_event.set()
            await asyncio.wait_for(service.quit_started.wait(), timeout=5)
            with pytest.raises(RuntimeError):
                await send_toggle(bus_address=session_bus_address)
            await asyncio.sleep(0.05)
            assert service.toggle_count == 1

            service.quit_release.set()
            await asyncio.wait_for(daemon_task, timeout=5)
        finally:
            service.quit_release.set()
            if not daemon_task.done():
                daemon_task.cancel()
                await asyncio.gather(daemon_task, return_exceptions=True)

    asyncio.run(scenario())


def test_interface_ignores_toggle_after_close(session_bus_address: str) -> None:
    service = FakeDictationService()

    async def scenario() -> None:
        bus = await MessageBus(bus_address=session_bus_address).connect()
        interface = VoxtypeInterface(service)
        bus.export(DBUS_OBJECT_PATH, interface)
        await bus.request_name(DBUS_SERVICE_NAME)
        try:
            await interface.close()
            await send_toggle(bus_address=session_bus_address)
            await asyncio.sleep(0.05)
        finally:
            bus.disconnect()  # type: ignore[no-untyped-call]

    asyncio.run(scenario())

    assert service.toggle_count == 0


def test_interface_name_and_path_are_exposed(session_bus_address: str) -> None:
    async def scenario() -> None:
        bus = await MessageBus(bus_address=session_bus_address).connect()
        interface = VoxtypeInterface(FakeDictationService())
        bus.export(DBUS_OBJECT_PATH, interface)
        await bus.request_name(DBUS_SERVICE_NAME)
        try:
            introspection = await bus.introspect(DBUS_SERVICE_NAME, DBUS_OBJECT_PATH)
            exported = next(
                interface
                for interface in introspection.interfaces
                if interface.name == DBUS_INTERFACE
            )
            assert [method.name for method in exported.methods] == ["Toggle"]
        finally:
            bus.disconnect()  # type: ignore[no-untyped-call]

    asyncio.run(scenario())
