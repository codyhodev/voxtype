import asyncio
import logging
import signal
from collections.abc import Callable
from typing import Protocol

from dbus_next.aio.message_bus import MessageBus
from dbus_next.constants import MessageType
from dbus_next.message import Message
from dbus_next.service import ServiceInterface, method

from voxtype.dictation import DictationState, StateListener
from voxtype.i18n import UiLanguage
from voxtype.tray import SniTray, tray_state_for_dictation

logger = logging.getLogger(__name__)

DBUS_SERVICE_NAME = "io.github.codyhodev.Voxtype"
DBUS_OBJECT_PATH = "/io/github/codyhodev/Voxtype"
DBUS_INTERFACE = "io.github.codyhodev.Voxtype"


class ToggleTarget(Protocol):
    async def toggle(self) -> None: ...


class DaemonTarget(ToggleTarget, Protocol):
    @property
    def state(self) -> DictationState: ...

    def add_state_listener(self, listener: StateListener) -> Callable[[], None]: ...

    async def quit(self) -> None: ...


class VoxtypeInterface(ServiceInterface):
    def __init__(self, service: ToggleTarget) -> None:
        super().__init__(DBUS_INTERFACE)
        self._service = service
        self._closed = False
        self._toggle_tasks: set[asyncio.Task[None]] = set()

    @method()  # type: ignore[untyped-decorator]
    async def Toggle(self) -> None:
        if self._closed:
            logger.debug("daemon 正在关闭，忽略 Toggle 调用")
            return
        task = asyncio.create_task(self._run_toggle())
        self._toggle_tasks.add(task)
        task.add_done_callback(self._toggle_tasks.discard)

    async def close(self) -> None:
        self._closed = True
        tasks = list(self._toggle_tasks)
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    async def _run_toggle(self) -> None:
        try:
            await self._service.toggle()
        except Exception:
            logger.exception("处理 Toggle 调用失败")


async def start_daemon_bus(
    service: ToggleTarget, *, bus_address: str | None = None
) -> tuple[MessageBus, VoxtypeInterface]:
    bus = await _connect(bus_address)
    interface = VoxtypeInterface(service)
    bus.export(DBUS_OBJECT_PATH, interface)
    await bus.request_name(DBUS_SERVICE_NAME)
    return bus, interface


async def send_toggle(*, bus_address: str | None = None) -> None:
    bus = await _connect(bus_address)
    try:
        reply = await bus.call(
            Message(
                destination=DBUS_SERVICE_NAME,
                path=DBUS_OBJECT_PATH,
                interface=DBUS_INTERFACE,
                member="Toggle",
            )
        )
    finally:
        bus.disconnect()  # type: ignore[no-untyped-call]
    if reply is None:
        raise RuntimeError("voxtype daemon 未响应 Toggle 调用")
    if reply.message_type is not MessageType.METHOD_RETURN:
        detail = reply.error_name or "未知错误"
        raise RuntimeError(f"无法调用 voxtype daemon 的 Toggle 方法：{detail}")


async def run_daemon(
    service: DaemonTarget,
    *,
    bus_address: str | None = None,
    stop_event: asyncio.Event | None = None,
    ui_language: UiLanguage = "zh",
) -> bool:
    stop = stop_event or asyncio.Event()
    restart_requested = False

    def request_restart() -> None:
        nonlocal restart_requested
        restart_requested = True
        stop.set()

    tray = SniTray(
        ui_language=ui_language,
        on_quit=stop.set,
        on_restart=request_restart,
    )
    bus, interface = await start_daemon_bus(service, bus_address=bus_address)
    tray.set_state(tray_state_for_dictation(service.state))
    remove_listener = service.add_state_listener(
        lambda state: tray.set_state(tray_state_for_dictation(state))
    )
    try:
        await tray.start(bus)
    except Exception:
        logger.exception("启动托盘失败")

    loop = asyncio.get_running_loop()
    registered_signals: list[signal.Signals] = []
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except (NotImplementedError, RuntimeError):
            continue
        registered_signals.append(sig)

    stop_task = asyncio.create_task(stop.wait())
    disconnect_task = asyncio.create_task(bus.wait_for_disconnect())  # type: ignore[no-untyped-call]
    try:
        _, pending = await asyncio.wait(
            {stop_task, disconnect_task}, return_when=asyncio.FIRST_COMPLETED
        )
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
    finally:
        for sig in registered_signals:
            loop.remove_signal_handler(sig)
        try:
            bus.unexport(DBUS_OBJECT_PATH, interface)
        except Exception:
            logger.debug("注销 daemon D-Bus 对象失败", exc_info=True)
        try:
            await interface.close()
        except Exception:
            logger.exception("关闭 D-Bus 接口失败")
        remove_listener()
        try:
            await tray.stop()
        except Exception:
            logger.exception("关闭托盘失败")
        try:
            await service.quit()
        except Exception:
            logger.exception("关闭听写服务失败")
        try:
            await bus.release_name(DBUS_SERVICE_NAME)
        except Exception:
            logger.debug("释放 daemon D-Bus 服务名失败", exc_info=True)
        bus.disconnect()  # type: ignore[no-untyped-call]
    return restart_requested


async def _connect(bus_address: str | None) -> MessageBus:
    if bus_address is None:
        bus = MessageBus()
    else:
        bus = MessageBus(bus_address=bus_address)
    return await bus.connect()
