# mypy: disable-error-code="name-defined,valid-type"
# ruff: noqa: F821, F722
import asyncio
import shutil
import subprocess
import threading
from collections.abc import Iterator
from pathlib import Path

import pytest
from dbus_next.aio.message_bus import MessageBus
from dbus_next.constants import MessageType
from dbus_next.message import Message
from dbus_next.service import ServiceInterface, method
from dbus_next.signature import Variant

from voxtype.cli import _default_daemon_runner
from voxtype.dbus_daemon import DBUS_SERVICE_NAME, run_daemon, send_toggle
from voxtype.dictation import DictationService, DictationState, Utterance
from voxtype.paste import PasteShortcut
from voxtype.tray import (
    DBUS_INTERFACE,
    DBUS_MENU_INTERFACE,
    DBUS_PATH,
    DBUS_SERVICE,
    SNI_ITEM_INTERFACE,
    SNI_ITEM_PATH,
    SNI_MENU_PATH,
    SniTray,
    TrayState,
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


class _ToggleService:
    def __init__(self) -> None:
        self.toggle_count = 0
        self.quit_count = 0

    async def toggle(self) -> None:
        self.toggle_count += 1

    async def quit(self) -> None:
        self.quit_count += 1


class FakeStatusNotifierWatcher(ServiceInterface):
    def __init__(self) -> None:
        super().__init__("org.kde.StatusNotifierWatcher")
        self.items: list[str] = []

    @method()  # type: ignore[untyped-decorator]
    def RegisterStatusNotifierItem(self, service: "s") -> None:
        self.items.append(service)


async def _wait_for(predicate: object, *, timeout: float = 2.0) -> None:
    for _ in range(int(timeout / 0.01)):
        if predicate():  # type: ignore[operator]
            return
        await asyncio.sleep(0.01)
    raise AssertionError("等待条件超时")


class _Recorder:
    def __init__(self, utterance: Utterance) -> None:
        self._utterance = utterance
        self.start_count = 0
        self.cancel_count = 0

    def start(self) -> None:
        self.start_count += 1

    def stop(self) -> Utterance:
        return self._utterance

    def cancel(self) -> None:
        self.cancel_count += 1
        self._utterance.audio_path.unlink(missing_ok=True)


class _Transcriber:
    def __init__(self) -> None:
        self.started = threading.Event()
        self.release = threading.Event()

    def load(self) -> None:
        pass

    def transcribe(self, audio_path: Path) -> str:
        self.started.set()
        self.release.wait(timeout=5)
        return "你好"


class _Clipboard:
    def write(self, text: str) -> None:
        pass

    def wait_until_ready(self, text: str) -> None:
        pass


class _Paster:
    def __init__(self) -> None:
        self.started = threading.Event()
        self.release = threading.Event()

    def paste(self, shortcut: PasteShortcut) -> None:
        self.started.set()
        self.release.wait(timeout=5)


def _dictation_state(service: DictationService) -> DictationState:
    return service.state


async def _name_has_owner(bus: MessageBus, name: str) -> bool:
    reply = await bus.call(
        Message(
            destination=DBUS_SERVICE,
            path=DBUS_PATH,
            interface=DBUS_INTERFACE,
            member="NameHasOwner",
            signature="s",
            body=[name],
        )
    )
    assert reply is not None
    assert reply.message_type is MessageType.METHOD_RETURN
    return bool(reply.body[0])


async def _click_menu_item(bus: MessageBus, destination: str, label: str) -> None:
    layout_reply = await bus.call(
        Message(
            destination=destination,
            path=SNI_MENU_PATH,
            interface=DBUS_MENU_INTERFACE,
            member="GetLayout",
            signature="iias",
            body=[0, -1, []],
        )
    )
    assert layout_reply is not None
    assert layout_reply.message_type is MessageType.METHOD_RETURN
    for child in layout_reply.body[1][2]:
        child_layout = child.value
        if child_layout[1]["label"].value == label:
            event_reply = await bus.call(
                Message(
                    destination=destination,
                    path=SNI_MENU_PATH,
                    interface=DBUS_MENU_INTERFACE,
                    member="Event",
                    signature="isvu",
                    body=[child_layout[0], "clicked", Variant("s", ""), 0],
                )
            )
            assert event_reply is not None
            assert event_reply.message_type is MessageType.METHOD_RETURN
            return
    raise AssertionError(f"未找到菜单项：{label}")


async def _get_all_item_properties(bus: MessageBus, destination: str) -> dict[str, object]:
    reply = await bus.call(
        Message(
            destination=destination,
            path=SNI_ITEM_PATH,
            interface="org.freedesktop.DBus.Properties",
            member="GetAll",
            signature="s",
            body=[SNI_ITEM_INTERFACE],
        )
    )
    assert reply is not None
    assert reply.message_type is MessageType.METHOD_RETURN
    return {name: variant.value for name, variant in reply.body[0].items()}


def test_tray_registers_with_sni_host_on_private_session_bus(
    session_bus_address: str,
) -> None:
    watcher = FakeStatusNotifierWatcher()

    async def scenario() -> None:
        bus = await MessageBus(bus_address=session_bus_address).connect()
        bus.export("/StatusNotifierWatcher", watcher)
        await bus.request_name("org.kde.StatusNotifierWatcher")
        tray = SniTray()
        try:
            await tray.start(bus)
            await _wait_for(lambda: bool(watcher.items))
            assert len(watcher.items) == 1

            properties = await _get_all_item_properties(bus, watcher.items[0])
            assert properties["Status"] == "Active"
            assert properties["Id"] == "voxtype"
            assert properties["Title"] == "voxtype"
        finally:
            await tray.stop()
            bus.disconnect()  # type: ignore[no-untyped-call]

    asyncio.run(scenario())


def test_tray_stop_releases_item_service_name_while_bus_stays_connected(
    session_bus_address: str,
) -> None:
    async def scenario() -> None:
        bus = await MessageBus(bus_address=session_bus_address).connect()
        tray = SniTray()
        try:
            await tray.start(bus)
            assert await _name_has_owner(bus, tray.item_service_name)
            await tray.stop()
            assert not await _name_has_owner(bus, tray.item_service_name)
        finally:
            await tray.stop()
            bus.disconnect()  # type: ignore[no-untyped-call]

    asyncio.run(scenario())


def test_tray_icon_differs_for_idle_recording_and_busy_states(
    session_bus_address: str,
) -> None:
    async def scenario() -> None:
        bus = await MessageBus(bus_address=session_bus_address).connect()
        tray = SniTray()
        try:
            await tray.start(bus)
            icons: dict[TrayState, str] = {}
            for state in (
                TrayState.IDLE,
                TrayState.RECORDING,
                TrayState.BUSY,
            ):
                tray.set_state(state)
                properties = await _get_all_item_properties(bus, tray.item_service_name)
                assert properties["IconPixmap"]
                icons[state] = repr((properties["IconName"], properties["IconPixmap"]))
            assert len(set(icons.values())) == 3
        finally:
            await tray.stop()
            bus.disconnect()  # type: ignore[no-untyped-call]

    asyncio.run(scenario())


def test_tray_tolerates_missing_host_and_registers_when_host_appears_later(
    session_bus_address: str,
) -> None:
    watcher = FakeStatusNotifierWatcher()

    async def scenario() -> None:
        bus = await MessageBus(bus_address=session_bus_address).connect()
        host_bus = await MessageBus(bus_address=session_bus_address).connect()
        tray = SniTray()
        try:
            await tray.start(bus)
            await asyncio.sleep(0.05)

            host_bus.export("/StatusNotifierWatcher", watcher)
            await host_bus.request_name("org.kde.StatusNotifierWatcher")
            await _wait_for(lambda: bool(watcher.items))
            assert watcher.items == [tray.item_service_name]
        finally:
            await tray.stop()
            host_bus.disconnect()  # type: ignore[no-untyped-call]
            bus.disconnect()  # type: ignore[no-untyped-call]

    asyncio.run(scenario())


def test_tray_icon_and_click_behavior_follow_dictation_session(
    session_bus_address: str, tmp_path: Path
) -> None:
    utterance_path = tmp_path / "utterance.wav"
    utterance_path.write_bytes(b"RIFF")
    recorder = _Recorder(Utterance(utterance_path, 1.0, False))
    transcriber = _Transcriber()
    paster = _Paster()
    service = DictationService(recorder, transcriber, _Clipboard(), paster)
    watcher = FakeStatusNotifierWatcher()

    async def scenario() -> None:
        host_bus = await MessageBus(bus_address=session_bus_address).connect()
        client_bus = await MessageBus(bus_address=session_bus_address).connect()
        stop_event = asyncio.Event()
        host_bus.export("/StatusNotifierWatcher", watcher)
        await host_bus.request_name("org.kde.StatusNotifierWatcher")
        daemon_task = asyncio.create_task(
            run_daemon(service, bus_address=session_bus_address, stop_event=stop_event)
        )
        try:
            await _wait_for(lambda: bool(watcher.items))
            item_name = watcher.items[0]

            idle_properties = await _get_all_item_properties(client_bus, item_name)
            idle_icon = idle_properties["IconName"]

            reply = await client_bus.call(
                Message(
                    destination=item_name,
                    path=SNI_ITEM_PATH,
                    interface=SNI_ITEM_INTERFACE,
                    member="Activate",
                    signature="ii",
                    body=[0, 0],
                )
            )
            assert reply is not None
            assert reply.message_type is MessageType.METHOD_RETURN
            assert recorder.start_count == 0
            assert _dictation_state(service) is DictationState.IDLE

            await service.toggle()
            recording_properties = await _get_all_item_properties(client_bus, item_name)
            recording_icon = recording_properties["IconName"]
            assert _dictation_state(service) is DictationState.RECORDING
            assert recording_icon != idle_icon

            await service.toggle()
            await asyncio.to_thread(transcriber.started.wait, 5)
            transcribing_properties = await _get_all_item_properties(client_bus, item_name)
            assert _dictation_state(service) is DictationState.TRANSCRIBING
            assert transcribing_properties["IconName"] != recording_icon
            assert transcribing_properties["IconName"] != idle_icon

            transcriber.release.set()
            await asyncio.to_thread(paster.started.wait, 5)
            pasting_properties = await _get_all_item_properties(client_bus, item_name)
            assert _dictation_state(service) is DictationState.PASTING
            assert pasting_properties["IconName"] == transcribing_properties["IconName"]

            paster.release.set()
            await service.wait_until_idle()
            final_properties = await _get_all_item_properties(client_bus, item_name)
            assert final_properties["IconName"] == idle_icon

            stop_event.set()
            await asyncio.wait_for(daemon_task, timeout=5)
        finally:
            transcriber.release.set()
            paster.release.set()
            if not daemon_task.done():
                daemon_task.cancel()
                await asyncio.gather(daemon_task, return_exceptions=True)
            client_bus.disconnect()  # type: ignore[no-untyped-call]
            host_bus.disconnect()  # type: ignore[no-untyped-call]

    asyncio.run(scenario())


def test_daemon_without_sni_host_serves_toggle_and_registers_when_host_appears(
    session_bus_address: str,
) -> None:
    service = _ToggleService()
    watcher = FakeStatusNotifierWatcher()

    async def scenario() -> None:
        host_bus = await MessageBus(bus_address=session_bus_address).connect()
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
            await _wait_for(lambda: service.toggle_count == 1)

            host_bus.export("/StatusNotifierWatcher", watcher)
            await host_bus.request_name("org.kde.StatusNotifierWatcher")
            await _wait_for(lambda: bool(watcher.items))

            stop_event.set()
            await asyncio.wait_for(daemon_task, timeout=5)
        finally:
            if not daemon_task.done():
                daemon_task.cancel()
                await asyncio.gather(daemon_task, return_exceptions=True)
            host_bus.disconnect()  # type: ignore[no-untyped-call]

    asyncio.run(scenario())

    assert service.toggle_count == 1
    assert service.quit_count == 1


_DICTATION_STATES = [
    pytest.param(DictationState.IDLE, id="idle"),
    pytest.param(DictationState.RECORDING, id="recording"),
    pytest.param(DictationState.TRANSCRIBING, id="transcribing"),
    pytest.param(DictationState.PASTING, id="pasting"),
]


@pytest.mark.parametrize("state", _DICTATION_STATES)
def test_tray_quit_cancels_active_dictation_and_releases_dbus_names(
    session_bus_address: str, tmp_path: Path, state: DictationState
) -> None:
    utterance_path = tmp_path / f"{state.value}.wav"
    utterance_path.write_bytes(b"RIFF")
    recorder = _Recorder(Utterance(utterance_path, 1.0, False))
    transcriber = _Transcriber()
    transcriber.release.set()
    paster = _Paster()
    paster.release.set()
    service = DictationService(recorder, transcriber, _Clipboard(), paster)
    watcher = FakeStatusNotifierWatcher()

    async def scenario() -> None:
        host_bus = await MessageBus(bus_address=session_bus_address).connect()
        client_bus = await MessageBus(bus_address=session_bus_address).connect()
        stop_event = asyncio.Event()
        host_bus.export("/StatusNotifierWatcher", watcher)
        await host_bus.request_name("org.kde.StatusNotifierWatcher")
        daemon_task = asyncio.create_task(
            run_daemon(service, bus_address=session_bus_address, stop_event=stop_event)
        )
        try:
            await _wait_for(lambda: bool(watcher.items))
            item_name = watcher.items[0]
            await _prepare_dictation_state(
                state,
                service,
                transcriber=transcriber,
                paster=paster,
            )

            await _click_menu_item(client_bus, item_name, "退出")
            if state is DictationState.PASTING:
                paster.release.set()
            restart_requested = await asyncio.wait_for(daemon_task, timeout=5)

            assert restart_requested is False
            assert _dictation_state(service) is DictationState.IDLE
            if state is DictationState.RECORDING:
                assert recorder.cancel_count == 1
            if state is not DictationState.IDLE:
                assert not utterance_path.exists()
            assert not await _name_has_owner(client_bus, DBUS_SERVICE_NAME)
            assert not await _name_has_owner(client_bus, item_name)
        finally:
            transcriber.release.set()
            paster.release.set()
            if not daemon_task.done():
                daemon_task.cancel()
                await asyncio.gather(daemon_task, return_exceptions=True)
            client_bus.disconnect()  # type: ignore[no-untyped-call]
            host_bus.disconnect()  # type: ignore[no-untyped-call]

    asyncio.run(scenario())


@pytest.mark.parametrize("state", _DICTATION_STATES)
def test_tray_restart_cancels_active_dictation_and_releases_dbus_names(
    session_bus_address: str, tmp_path: Path, state: DictationState
) -> None:
    utterance_path = tmp_path / f"{state.value}.wav"
    utterance_path.write_bytes(b"RIFF")
    recorder = _Recorder(Utterance(utterance_path, 1.0, False))
    transcriber = _Transcriber()
    transcriber.release.set()
    paster = _Paster()
    paster.release.set()
    service = DictationService(recorder, transcriber, _Clipboard(), paster)
    watcher = FakeStatusNotifierWatcher()

    async def scenario() -> None:
        host_bus = await MessageBus(bus_address=session_bus_address).connect()
        client_bus = await MessageBus(bus_address=session_bus_address).connect()
        stop_event = asyncio.Event()
        host_bus.export("/StatusNotifierWatcher", watcher)
        await host_bus.request_name("org.kde.StatusNotifierWatcher")
        daemon_task = asyncio.create_task(
            run_daemon(service, bus_address=session_bus_address, stop_event=stop_event)
        )
        try:
            await _wait_for(lambda: bool(watcher.items))
            item_name = watcher.items[0]
            await _prepare_dictation_state(
                state,
                service,
                transcriber=transcriber,
                paster=paster,
            )

            await _click_menu_item(client_bus, item_name, "重启")
            if state is DictationState.PASTING:
                paster.release.set()
            restart_requested = await asyncio.wait_for(daemon_task, timeout=5)

            assert restart_requested is True
            assert _dictation_state(service) is DictationState.IDLE
            if state is DictationState.RECORDING:
                assert recorder.cancel_count == 1
            if state is not DictationState.IDLE:
                assert not utterance_path.exists()
            assert not await _name_has_owner(client_bus, DBUS_SERVICE_NAME)
            assert not await _name_has_owner(client_bus, item_name)
        finally:
            transcriber.release.set()
            paster.release.set()
            if not daemon_task.done():
                daemon_task.cancel()
                await asyncio.gather(daemon_task, return_exceptions=True)
            client_bus.disconnect()  # type: ignore[no-untyped-call]
            host_bus.disconnect()  # type: ignore[no-untyped-call]

    asyncio.run(scenario())


async def _prepare_dictation_state(
    state: DictationState,
    service: DictationService,
    *,
    transcriber: _Transcriber,
    paster: _Paster,
) -> None:
    if state is DictationState.IDLE:
        return
    await service.toggle()
    if state is DictationState.RECORDING:
        return
    if state is DictationState.TRANSCRIBING:
        transcriber.release.clear()
    else:
        paster.release.clear()
    await service.toggle()
    if state is DictationState.TRANSCRIBING:
        await asyncio.to_thread(transcriber.started.wait, 5)
        assert _dictation_state(service) is DictationState.TRANSCRIBING
        return
    await asyncio.to_thread(paster.started.wait, 5)
    assert _dictation_state(service) is DictationState.PASTING


def test_default_daemon_runner_restarts_process_without_waiting_for_blocked_transcription(
    session_bus_address: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DBUS_SESSION_BUS_ADDRESS", session_bus_address)
    utterance_path = tmp_path / "restart-transcribing.wav"
    utterance_path.write_bytes(b"RIFF")
    recorder = _Recorder(Utterance(utterance_path, 1.0, False))
    transcriber = _Transcriber()
    paster = _Paster()
    paster.release.set()
    service = DictationService(recorder, transcriber, _Clipboard(), paster)
    watcher = FakeStatusNotifierWatcher()
    restarted = threading.Event()
    runner_results: list[int] = []
    daemon_thread = threading.Thread(
        target=lambda: runner_results.append(
            _default_daemon_runner(
                service,
                ui_language="en",
                process_restarter=restarted.set,
            )
        ),
        daemon=True,
    )

    async def scenario() -> None:
        host_bus = await MessageBus(bus_address=session_bus_address).connect()
        client_bus = await MessageBus(bus_address=session_bus_address).connect()
        host_bus.export("/StatusNotifierWatcher", watcher)
        await host_bus.request_name("org.kde.StatusNotifierWatcher")
        try:
            daemon_thread.start()
            await _wait_for(lambda: bool(watcher.items))
            item_name = watcher.items[0]
            await send_toggle(bus_address=session_bus_address)
            await send_toggle(bus_address=session_bus_address)
            await asyncio.to_thread(transcriber.started.wait, 5)
            assert _dictation_state(service) is DictationState.TRANSCRIBING

            await _click_menu_item(client_bus, item_name, "Restart")
            did_restart = await asyncio.to_thread(restarted.wait, 3)

            assert did_restart is True
            assert not utterance_path.exists()
            assert not await _name_has_owner(client_bus, DBUS_SERVICE_NAME)
            assert not await _name_has_owner(client_bus, item_name)
        finally:
            transcriber.release.set()
            paster.release.set()
            daemon_thread.join(timeout=5)
            client_bus.disconnect()  # type: ignore[no-untyped-call]
            host_bus.disconnect()  # type: ignore[no-untyped-call]

    asyncio.run(scenario())

    assert runner_results == [0]


@pytest.mark.parametrize(
    ("ui_language", "expected_labels"),
    [("zh", ["退出", "重启"]), ("en", ["Quit", "Restart"])],
)
def test_tray_context_menu_has_quit_and_restart_actions(
    session_bus_address: str, ui_language: str, expected_labels: list[str]
) -> None:
    quit_calls: list[str] = []
    restart_calls: list[str] = []

    async def scenario() -> None:
        bus = await MessageBus(bus_address=session_bus_address).connect()
        tray = SniTray(
            ui_language=ui_language,
            on_quit=lambda: quit_calls.append("quit"),
            on_restart=lambda: restart_calls.append("restart"),
        )
        try:
            await tray.start(bus)
            layout_reply = await bus.call(
                Message(
                    destination=tray.item_service_name,
                    path=SNI_MENU_PATH,
                    interface=DBUS_MENU_INTERFACE,
                    member="GetLayout",
                    signature="iias",
                    body=[0, -1, []],
                )
            )
            assert layout_reply is not None
            assert layout_reply.message_type is MessageType.METHOD_RETURN
            layout = layout_reply.body[1]
            assert layout[0] == 0
            children = layout[2]
            labels: list[str] = []
            ids_by_label: dict[str, int] = {}
            for child in children:
                child_layout = child.value
                child_id = child_layout[0]
                label = child_layout[1]["label"].value
                labels.append(label)
                ids_by_label[label] = child_id
            assert labels == expected_labels

            for label, callback_calls in (
                (expected_labels[0], quit_calls),
                (expected_labels[1], restart_calls),
            ):
                event_reply = await bus.call(
                    Message(
                        destination=tray.item_service_name,
                        path=SNI_MENU_PATH,
                        interface=DBUS_MENU_INTERFACE,
                        member="Event",
                        signature="isvu",
                        body=[ids_by_label[label], "clicked", Variant("s", ""), 0],
                    )
                )
                assert event_reply is not None
                assert event_reply.message_type is MessageType.METHOD_RETURN
                assert len(callback_calls) == 1
        finally:
            await tray.stop()
            bus.disconnect()  # type: ignore[no-untyped-call]

    asyncio.run(scenario())

    assert quit_calls == ["quit"]
    assert restart_calls == ["restart"]
