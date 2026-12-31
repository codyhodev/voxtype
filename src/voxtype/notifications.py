import asyncio
from typing import Protocol

from dbus_next.aio.message_bus import MessageBus
from dbus_next.constants import MessageType
from dbus_next.message import Message

NOTIFICATION_DESTINATION = "org.freedesktop.Notifications"
NOTIFICATION_PATH = "/org/freedesktop/Notifications"
NOTIFICATION_INTERFACE = "org.freedesktop.Notifications"
NOTIFICATION_TIMEOUT_SECONDS = 5.0


class Notifier(Protocol):
    def notify(self, message: str) -> None: ...


class FreedesktopNotifier:
    def __init__(
        self,
        *,
        bus_address: str | None = None,
        timeout: float = NOTIFICATION_TIMEOUT_SECONDS,
    ) -> None:
        self._bus_address = bus_address
        self._timeout = timeout

    def notify(self, message: str) -> None:
        asyncio.run(
            _send_notification(
                message,
                bus_address=self._bus_address,
                timeout=self._timeout,
            )
        )


async def _send_notification(
    message: str,
    *,
    bus_address: str | None,
    timeout: float,
) -> None:
    if bus_address is None:
        bus = MessageBus()
    else:
        bus = MessageBus(bus_address=bus_address)
    bus = await bus.connect()
    try:
        try:
            reply = await asyncio.wait_for(
                bus.call(
                    Message(
                        destination=NOTIFICATION_DESTINATION,
                        path=NOTIFICATION_PATH,
                        interface=NOTIFICATION_INTERFACE,
                        member="Notify",
                        signature="susssasa{sv}i",
                        body=["voxtype", 0, "", "voxtype", message, [], {}, -1],
                    )
                ),
                timeout=timeout,
            )
        except TimeoutError as exc:
            raise RuntimeError("发送桌面通知超时") from exc
    finally:
        bus.disconnect()  # type: ignore[no-untyped-call]
    if reply is None:
        raise RuntimeError("桌面通知服务未响应")
    if reply.message_type is not MessageType.METHOD_RETURN:
        detail = reply.error_name or "未知错误"
        raise RuntimeError(f"无法发送桌面通知：{detail}")
