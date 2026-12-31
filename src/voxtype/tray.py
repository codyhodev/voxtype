import asyncio
import logging
import os
from collections.abc import Callable
from enum import Enum
from functools import cache

from dbus_next.aio.message_bus import MessageBus
from dbus_next.constants import MessageType, PropertyAccess
from dbus_next.errors import DBusError
from dbus_next.message import Message
from dbus_next.service import ServiceInterface, dbus_property, method, signal
from dbus_next.signature import Variant

from voxtype.dictation import DictationState
from voxtype.i18n import UiLanguage, menu_labels

logger = logging.getLogger(__name__)

SNI_ITEM_INTERFACE = "org.kde.StatusNotifierItem"
SNI_ITEM_PATH = "/StatusNotifierItem"
SNI_WATCHER_SERVICE = "org.kde.StatusNotifierWatcher"
SNI_WATCHER_PATH = "/StatusNotifierWatcher"
SNI_WATCHER_INTERFACE = "org.kde.StatusNotifierWatcher"
SNI_MENU_PATH = "/StatusNotifierMenu"
DBUS_MENU_INTERFACE = "com.canonical.dbusmenu"
MENU_ROOT_ID = 0
MENU_QUIT_ID = 1
MENU_RESTART_ID = 2
DBUS_SERVICE = "org.freedesktop.DBus"
DBUS_PATH = "/org/freedesktop/DBus"
DBUS_INTERFACE = "org.freedesktop.DBus"
REGISTRATION_TIMEOUT_SECONDS = 5.0


class TrayState(Enum):
    IDLE = "idle"
    RECORDING = "recording"
    BUSY = "busy"


def tray_state_for_dictation(state: DictationState) -> TrayState:
    if state is DictationState.RECORDING:
        return TrayState.RECORDING
    if state in (DictationState.TRANSCRIBING, DictationState.PASTING):
        return TrayState.BUSY
    return TrayState.IDLE


ICON_SIZE = 22
ICON_NAMES = {
    TrayState.IDLE: "audio-input-microphone",
    TrayState.RECORDING: "media-record",
    TrayState.BUSY: "process-working",
}


@cache
def _icon_pixmaps(state: TrayState) -> list[object]:
    width = ICON_SIZE
    height = ICON_SIZE
    pixels = bytearray(width * height * 4)
    center = (width - 1) / 2

    def set_pixel(x: int, y: int, red: int, green: int, blue: int) -> None:
        offset = (y * width + x) * 4
        pixels[offset] = 0xFF
        pixels[offset + 1] = red
        pixels[offset + 2] = green
        pixels[offset + 3] = blue

    for y in range(height):
        for x in range(width):
            distance = ((x - center) ** 2 + (y - center) ** 2) ** 0.5
            if state is TrayState.IDLE and distance <= 7:
                set_pixel(x, y, 148, 163, 184)
            elif state is TrayState.RECORDING and distance <= 8:
                set_pixel(x, y, 239, 68, 68)
            elif state is TrayState.BUSY and 4 <= distance <= 8:
                set_pixel(x, y, 245, 158, 11)

    return [[width, height, bytes(pixels)]]


class StatusNotifierItem(ServiceInterface):
    def __init__(self) -> None:
        super().__init__(SNI_ITEM_INTERFACE)
        self._state = TrayState.IDLE

    @dbus_property(access=PropertyAccess.READ)  # type: ignore[untyped-decorator]
    def Category(self) -> "s":  # type: ignore[name-defined]  # noqa: F821
        return "ApplicationStatus"

    @dbus_property(access=PropertyAccess.READ)  # type: ignore[untyped-decorator]
    def Id(self) -> "s":  # type: ignore[name-defined]  # noqa: F821
        return "voxtype"

    @dbus_property(access=PropertyAccess.READ)  # type: ignore[untyped-decorator]
    def Title(self) -> "s":  # type: ignore[name-defined]  # noqa: F821
        return "voxtype"

    @dbus_property(access=PropertyAccess.READ)  # type: ignore[untyped-decorator]
    def Status(self) -> "s":  # type: ignore[name-defined]  # noqa: F821
        return "Active"

    @dbus_property(access=PropertyAccess.READ)  # type: ignore[untyped-decorator]
    def WindowId(self) -> "i":  # type: ignore[name-defined]  # noqa: F821
        return 0

    @dbus_property(access=PropertyAccess.READ)  # type: ignore[untyped-decorator]
    def IconName(self) -> "s":  # type: ignore[name-defined]  # noqa: F821
        return ICON_NAMES[self._state]

    @dbus_property(access=PropertyAccess.READ)  # type: ignore[untyped-decorator]
    def IconPixmap(
        self,
    ) -> "a(iiay)":  # type: ignore[valid-type]  # noqa: F821, F722
        return _icon_pixmaps(self._state)

    @dbus_property(access=PropertyAccess.READ)  # type: ignore[untyped-decorator]
    def OverlayIconName(self) -> "s":  # type: ignore[name-defined]  # noqa: F821
        return ""

    @dbus_property(access=PropertyAccess.READ)  # type: ignore[untyped-decorator]
    def OverlayIconPixmap(
        self,
    ) -> "a(iiay)":  # type: ignore[valid-type]  # noqa: F821, F722
        return []

    @dbus_property(access=PropertyAccess.READ)  # type: ignore[untyped-decorator]
    def AttentionIconName(self) -> "s":  # type: ignore[name-defined]  # noqa: F821
        return ""

    @dbus_property(access=PropertyAccess.READ)  # type: ignore[untyped-decorator]
    def AttentionIconPixmap(
        self,
    ) -> "a(iiay)":  # type: ignore[valid-type]  # noqa: F821, F722
        return []

    @dbus_property(access=PropertyAccess.READ)  # type: ignore[untyped-decorator]
    def AttentionMovieName(self) -> "s":  # type: ignore[name-defined]  # noqa: F821
        return ""

    @dbus_property(access=PropertyAccess.READ)  # type: ignore[untyped-decorator]
    def ToolTip(
        self,
    ) -> "(sa(iiay)ss)":  # type: ignore[valid-type]  # noqa: F821, F722
        return [
            ICON_NAMES[self._state],
            _icon_pixmaps(self._state),
            "voxtype",
            self._state.value,
        ]

    @dbus_property(access=PropertyAccess.READ)  # type: ignore[untyped-decorator]
    def ItemIsMenu(self) -> "b":  # type: ignore[name-defined]  # noqa: F821
        return False

    @dbus_property(access=PropertyAccess.READ)  # type: ignore[untyped-decorator]
    def Menu(self) -> "o":  # type: ignore[name-defined]  # noqa: F821
        return SNI_MENU_PATH

    @method()  # type: ignore[untyped-decorator]
    def ContextMenu(
        self,
        x: "i",  # type: ignore[name-defined]  # noqa: F821
        y: "i",  # type: ignore[name-defined]  # noqa: F821
    ) -> None:
        pass

    @method()  # type: ignore[untyped-decorator]
    def Activate(
        self,
        x: "i",  # type: ignore[name-defined]  # noqa: F821
        y: "i",  # type: ignore[name-defined]  # noqa: F821
    ) -> None:
        pass

    @method()  # type: ignore[untyped-decorator]
    def SecondaryActivate(
        self,
        x: "i",  # type: ignore[name-defined]  # noqa: F821
        y: "i",  # type: ignore[name-defined]  # noqa: F821
    ) -> None:
        pass

    @method()  # type: ignore[untyped-decorator]
    def Scroll(
        self,
        delta: "i",  # type: ignore[name-defined]  # noqa: F821
        orientation: "s",  # type: ignore[name-defined]  # noqa: F821
    ) -> None:
        pass

    @signal()  # type: ignore[untyped-decorator]
    def NewIcon(self) -> None:
        pass

    @signal()  # type: ignore[untyped-decorator]
    def NewToolTip(self) -> None:
        pass

    def set_state(self, state: TrayState) -> None:
        if state is self._state:
            return
        self._state = state
        self.emit_properties_changed(
            {
                "IconName": ICON_NAMES[self._state],
                "IconPixmap": _icon_pixmaps(self._state),
                "ToolTip": self.ToolTip,
            }
        )
        self.NewIcon()
        self.NewToolTip()


class TrayMenu(ServiceInterface):
    def __init__(
        self,
        *,
        quit_label: str,
        restart_label: str,
        on_quit: Callable[[], None] | None,
        on_restart: Callable[[], None] | None,
    ) -> None:
        super().__init__(DBUS_MENU_INTERFACE)
        self._quit_label = quit_label
        self._restart_label = restart_label
        self._on_quit = on_quit
        self._on_restart = on_restart
        self._revision = 1

    @dbus_property(access=PropertyAccess.READ)  # type: ignore[untyped-decorator]
    def Version(self) -> "u":  # type: ignore[name-defined]  # noqa: F821
        return 3

    @dbus_property(access=PropertyAccess.READ)  # type: ignore[untyped-decorator]
    def Status(self) -> "s":  # type: ignore[name-defined]  # noqa: F821
        return "normal"

    @dbus_property(access=PropertyAccess.READ)  # type: ignore[untyped-decorator]
    def TextDirection(self) -> "s":  # type: ignore[name-defined]  # noqa: F821
        return "ltr"

    @dbus_property(access=PropertyAccess.READ)  # type: ignore[untyped-decorator]
    def IconThemePath(
        self,
    ) -> "as":  # type: ignore[valid-type]  # noqa: F821, F722
        return []

    def _item_properties(self, item_id: int) -> dict[str, Variant]:
        if item_id == MENU_ROOT_ID:
            return {"children-display": Variant("s", "submenu")}
        labels = {
            MENU_QUIT_ID: self._quit_label,
            MENU_RESTART_ID: self._restart_label,
        }
        if item_id not in labels:
            raise DBusError(  # type: ignore[no-untyped-call]
                "com.canonical.dbusmenu.Error.UnknownId",
                f"未知菜单项：{item_id}",
            )
        return {
            "label": Variant("s", labels[item_id]),
            "enabled": Variant("b", True),
            "visible": Variant("b", True),
            "type": Variant("s", "standard"),
        }

    def _filtered_properties(self, item_id: int, property_names: list[str]) -> dict[str, Variant]:
        properties = self._item_properties(item_id)
        if not property_names:
            return properties
        return {name: value for name, value in properties.items() if name in property_names}

    def _layout(
        self, item_id: int, recursion_depth: int, property_names: list[str]
    ) -> list[object]:
        properties = self._filtered_properties(item_id, property_names)
        children: list[Variant] = []
        if item_id == MENU_ROOT_ID and recursion_depth != 0:
            for child_id in (MENU_QUIT_ID, MENU_RESTART_ID):
                child_recursion = -1 if recursion_depth < 0 else recursion_depth - 1
                children.append(
                    Variant(
                        "(ia{sv}av)",
                        self._layout(child_id, child_recursion, property_names),
                    )
                )
        return [item_id, properties, children]

    @method()  # type: ignore[untyped-decorator]
    def GetLayout(
        self,
        parent_id: "i",  # type: ignore[name-defined]  # noqa: F821
        recursion_depth: "i",  # type: ignore[name-defined]  # noqa: F821
        property_names: "as",  # type: ignore[valid-type]  # noqa: F821, F722
    ) -> "u(ia{sv}av)":  # type: ignore[valid-type]  # noqa: F821, F722
        return [self._revision, self._layout(parent_id, recursion_depth, list(property_names))]

    @method()  # type: ignore[untyped-decorator]
    def GetGroupProperties(
        self,
        ids: "ai",  # type: ignore[name-defined]  # noqa: F821
        property_names: "as",  # type: ignore[valid-type]  # noqa: F821, F722
    ) -> "a(ia{sv})":  # type: ignore[valid-type]  # noqa: F821, F722
        target_ids = list(ids) if ids else [MENU_ROOT_ID, MENU_QUIT_ID, MENU_RESTART_ID]
        return [
            [item_id, self._filtered_properties(item_id, list(property_names))]
            for item_id in target_ids
            if item_id in (MENU_ROOT_ID, MENU_QUIT_ID, MENU_RESTART_ID)
        ]

    @method()  # type: ignore[untyped-decorator]
    def GetProperty(
        self,
        item_id: "i",  # type: ignore[name-defined]  # noqa: F821
        name: "s",  # type: ignore[name-defined]  # noqa: F821
    ) -> "v":  # type: ignore[name-defined]  # noqa: F821
        properties = self._item_properties(item_id)
        if name not in properties:
            raise DBusError(  # type: ignore[no-untyped-call]
                "com.canonical.dbusmenu.Error.UnknownProperty",
                f"未知菜单属性：{name}",
            )
        return properties[name]

    def _handle_event(self, item_id: int, event_id: str) -> None:
        if event_id != "clicked":
            return
        callback: Callable[[], None] | None = None
        if item_id == MENU_QUIT_ID:
            callback = self._on_quit
        elif item_id == MENU_RESTART_ID:
            callback = self._on_restart
        if callback is None:
            return
        try:
            callback()
        except Exception:
            logger.exception("执行托盘菜单动作失败")

    @method()  # type: ignore[untyped-decorator]
    def Event(
        self,
        item_id: "i",  # type: ignore[name-defined]  # noqa: F821
        event_id: "s",  # type: ignore[name-defined]  # noqa: F821
        data: "v",  # type: ignore[name-defined]  # noqa: F821
        timestamp: "u",  # type: ignore[name-defined]  # noqa: F821
    ) -> None:
        self._handle_event(item_id, event_id)

    @method()  # type: ignore[untyped-decorator]
    def EventGroup(
        self,
        events: "a(isvu)",  # type: ignore[valid-type]  # noqa: F821, F722
    ) -> None:
        for event in events:
            item_id, event_id, _data, _timestamp = event
            self._handle_event(item_id, event_id)

    @method()  # type: ignore[untyped-decorator]
    def AboutToShow(
        self,
        item_id: "i",  # type: ignore[name-defined]  # noqa: F821
    ) -> "b":  # type: ignore[name-defined]  # noqa: F821
        return False

    @method()  # type: ignore[untyped-decorator]
    def AboutToShowGroup(
        self,
        ids: "ai",  # type: ignore[name-defined]  # noqa: F821
    ) -> "aiai":  # type: ignore[name-defined]  # noqa: F821
        return [[], []]


class SniTray:
    def __init__(
        self,
        *,
        ui_language: UiLanguage = "zh",
        on_quit: Callable[[], None] | None = None,
        on_restart: Callable[[], None] | None = None,
    ) -> None:
        self._item = StatusNotifierItem()
        quit_label, restart_label = menu_labels(ui_language)
        self._menu = TrayMenu(
            quit_label=quit_label,
            restart_label=restart_label,
            on_quit=on_quit,
            on_restart=on_restart,
        )
        self._item_service_name = f"org.kde.StatusNotifierItem-{os.getpid()}-1"
        self._bus: MessageBus | None = None
        self._stopped = False
        self._watcher_watch_added = False
        self._message_handler_added = False
        self._registration_tasks: set[asyncio.Task[None]] = set()

    @property
    def item_service_name(self) -> str:
        return self._item_service_name

    async def start(self, bus: MessageBus) -> None:
        self._bus = bus
        self._stopped = False
        bus.export(SNI_ITEM_PATH, self._item)
        bus.export(SNI_MENU_PATH, self._menu)
        await bus.request_name(self._item_service_name)
        bus.add_message_handler(self._handle_bus_message)
        self._message_handler_added = True
        await self._watch_watcher_name()
        await self._register()

    async def stop(self) -> None:
        self._stopped = True
        for task in list(self._registration_tasks):
            task.cancel()
        if self._registration_tasks:
            await asyncio.gather(*self._registration_tasks, return_exceptions=True)
        self._registration_tasks.clear()
        bus = self._bus
        self._bus = None
        if bus is not None:
            if self._message_handler_added:
                bus.remove_message_handler(self._handle_bus_message)
                self._message_handler_added = False
            if self._watcher_watch_added:
                await self._unwatch_watcher_name(bus)
            for path, interface in (
                (SNI_ITEM_PATH, self._item),
                (SNI_MENU_PATH, self._menu),
            ):
                try:
                    bus.unexport(path, interface)
                except Exception:
                    logger.debug("注销 SNI 托盘对象失败", exc_info=True)
            try:
                await bus.release_name(self._item_service_name)
            except Exception:
                logger.debug("释放 SNI 托盘服务名失败", exc_info=True)

    def set_state(self, state: TrayState) -> None:
        self._item.set_state(state)

    def _watcher_match_rule(self) -> str:
        return (
            f"type='signal',sender='{DBUS_SERVICE}',interface='{DBUS_INTERFACE}',"
            f"path='{DBUS_PATH}',member='NameOwnerChanged',"
            f"arg0='{SNI_WATCHER_SERVICE}'"
        )

    async def _watch_watcher_name(self) -> None:
        bus = self._bus
        if bus is None:
            return
        self._watcher_watch_added = await self._update_watcher_match(bus, "AddMatch")

    async def _unwatch_watcher_name(self, bus: MessageBus) -> None:
        self._watcher_watch_added = False
        await self._update_watcher_match(bus, "RemoveMatch")

    async def _update_watcher_match(self, bus: MessageBus, member: str) -> bool:
        try:
            await bus.call(
                Message(
                    destination=DBUS_SERVICE,
                    path=DBUS_PATH,
                    interface=DBUS_INTERFACE,
                    member=member,
                    signature="s",
                    body=[self._watcher_match_rule()],
                )
            )
        except Exception as exc:
            logger.debug("更新 SNI host 名称监听失败（%s）：%s", member, exc)
            return False
        return True

    def _handle_bus_message(self, message: Message) -> None:
        if (
            message.message_type is not MessageType.SIGNAL
            or message.interface != DBUS_INTERFACE
            or message.member != "NameOwnerChanged"
            or message.path != DBUS_PATH
            or len(message.body) < 3
        ):
            return
        name, _old_owner, new_owner = message.body[0], message.body[1], message.body[2]
        if name != SNI_WATCHER_SERVICE or not new_owner:
            return
        if self._stopped or self._bus is None:
            return
        task = asyncio.create_task(self._register())
        self._registration_tasks.add(task)
        task.add_done_callback(self._registration_tasks.discard)

    async def _register(self) -> None:
        bus = self._bus
        if bus is None or self._stopped:
            return
        try:
            reply = await asyncio.wait_for(
                bus.call(
                    Message(
                        destination=SNI_WATCHER_SERVICE,
                        path=SNI_WATCHER_PATH,
                        interface=SNI_WATCHER_INTERFACE,
                        member="RegisterStatusNotifierItem",
                        signature="s",
                        body=[self._item_service_name],
                    )
                ),
                timeout=REGISTRATION_TIMEOUT_SECONDS,
            )
        except Exception as exc:
            logger.debug("SNI host 注册失败：%s", exc)
            return
        if reply is None:
            logger.debug("SNI host 未响应托盘注册")
        elif reply.message_type is not MessageType.METHOD_RETURN:
            logger.debug("SNI host 注册返回错误：%s", reply.error_name)
