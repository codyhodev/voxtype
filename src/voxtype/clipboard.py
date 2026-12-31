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

    def wait_until_ready(self, text: str) -> None:
        deadline = time.monotonic() + self._ready_timeout
        while True:
            remaining = max(deadline - time.monotonic(), 0.0)
            try:
                result = subprocess.run(
                    ["wl-paste", "--no-newline"],
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    check=False,
                    timeout=max(min(remaining, 0.5), 0.05),
                )
            except FileNotFoundError as exc:
                raise RuntimeError("未找到 wl-paste，无法确认剪贴板就绪") from exc
            except subprocess.TimeoutExpired:
                result = None
            if result is not None and result.returncode == 0 and result.stdout == text:
                return
            if time.monotonic() >= deadline:
                raise RuntimeError("wl-copy 写入后剪贴板未就绪")
            time.sleep(self._poll_interval)
