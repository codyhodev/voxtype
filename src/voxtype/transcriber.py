from pathlib import Path
from typing import Protocol, cast


class _FunASRModel(Protocol):
    def generate(self, *, input: str, language: str) -> object: ...


class FunASRTranscriber:
    def __init__(self, *, model_id: str, device: str, language: str) -> None:
        self._model_id = model_id
        self._device = device
        self._language = language
        self._model: _FunASRModel | None = None

    def load(self) -> None:
        if self._model is not None:
            return
        from funasr import AutoModel  # type: ignore[import-untyped]

        model = AutoModel(model=self._model_id, device=self._device)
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
    return str(rich_transcription_postprocess(text))
