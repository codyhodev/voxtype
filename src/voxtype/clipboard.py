import subprocess


class WlClipboard:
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
