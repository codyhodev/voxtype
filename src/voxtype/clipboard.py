import subprocess
import time

CLIPBOARD_READY_TIMEOUT_SECONDS = 1.0
CLIPBOARD_READY_POLL_INTERVAL_SECONDS = 0.02


class WlClipboard:
    def __init__(
        self,
        *,
        ready_timeout: float = CLIPBOARD_READY_TIMEOUT_SECONDS,
        poll_interval: float = CLIPBOARD_READY_POLL_INTERVAL_SECONDS,
    ) -> None:
        self._ready_timeout = ready_timeout
        self._poll_interval = poll_interval

    def write(self, text: str) -> None:
        result = subprocess.run(
            ["wl-copy"],
            input=text,
            text=True,
            encoding="utf-8",
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            check=False,
        )
        if result.returncode != 0:
            raise RuntimeError(f"wl-copy 写入剪贴板失败：退出码 {result.returncode}")

    def wait_until_ready(self) -> None:
        deadline = time.monotonic() + self._ready_timeout
        while True:
            try:
                result = subprocess.run(
                    ["wl-paste", "--list-types"],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    check=False,
                )
            except FileNotFoundError:
                time.sleep(self._poll_interval)
                return
            if result.returncode == 0:
                return
            if time.monotonic() >= deadline:
                raise RuntimeError("wl-copy 写入后剪贴板未就绪")
            time.sleep(self._poll_interval)
