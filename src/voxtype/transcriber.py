import re
from pathlib import Path
from typing import Protocol, cast

_RICH_TAG_PATTERN = re.compile(r"<\|[^|]+\|>")
_LANGUAGE_TAGS = frozenset({"<|zh|>", "<|en|>", "<|yue|>", "<|ja|>", "<|ko|>"})


class _FunASRModel(Protocol):
    def generate(self, *, input: str, language: str) -> object: ...


_MISSING_PYTORCH_MESSAGE = (
    "缺少 PyTorch：FunASR 加载模型需要 PyTorch。"
    "请按推理设备安装依赖后重试："
    "CPU 执行 `uv sync --extra cpu` 或 `uv tool install --force './[cpu]'`；"
    "CUDA 12.6 执行 `uv sync --extra cuda` 或 `uv tool install --force './[cuda]'`。"
)


def _is_missing_pytorch_error(error: ModuleNotFoundError) -> bool:
    return error.name == "torch" or "PyTorch" in str(error)


class FunASRTranscriber:
    def __init__(self, *, model_id: str, device: str, language: str) -> None:
        self._model_id = model_id
        self._device = device
        self._language = language
        self._model: _FunASRModel | None = None

    def load(self) -> None:
        if self._model is not None:
            return
        try:
            from funasr import AutoModel  # type: ignore[import-untyped]

            model = AutoModel(model=self._model_id, device=self._device)
        except ModuleNotFoundError as exc:
            if _is_missing_pytorch_error(exc):
                raise RuntimeError(_MISSING_PYTORCH_MESSAGE) from exc
            raise
        self._model = cast(_FunASRModel, model)

    def transcribe(self, audio_path: Path) -> str:
        if self._model is None:
            raise RuntimeError("FunASR 模型尚未加载")
        result = self._model.generate(input=str(audio_path), language=self._language)
        return _extract_text(result)


def _extract_text(result: object) -> str:
    if isinstance(result, str):
        return _postprocess_text(result)
    if not isinstance(result, list):
        return ""
    texts: list[str] = []
    for item in result:
        if isinstance(item, dict):
            text = item.get("text")
            if isinstance(text, str):
                texts.append(text)
    return _postprocess_text("".join(texts))


def _postprocess_text(text: str) -> str:
    if "<|nospeech|>" in text:
        return ""
    if "<|" not in text:
        return text
    try:
        from funasr.utils.postprocess_utils import (  # type: ignore[import-untyped]
            rich_transcription_postprocess,
        )
    except Exception:
        return text
    sanitized = _RICH_TAG_PATTERN.sub(
        lambda match: match.group(0) if match.group(0) in _LANGUAGE_TAGS else "",
        text,
    )
    return str(rich_transcription_postprocess(sanitized))
