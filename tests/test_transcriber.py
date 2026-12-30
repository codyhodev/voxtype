import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest

from voxtype.transcriber import FunASRTranscriber


class FakeAutoModel:
    instances: list["FakeAutoModel"] = []

    def __init__(self, **kwargs: Any) -> None:
        self.init_kwargs = kwargs
        self.generate_calls: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
        FakeAutoModel.instances.append(self)

    def generate(self, *args: Any, **kwargs: Any) -> list[dict[str, str]]:
        self.generate_calls.append((args, kwargs))
        return [{"text": " 你好世界 "}]


def _install_fake_funasr(monkeypatch: pytest.MonkeyPatch) -> None:
    FakeAutoModel.instances.clear()
    module = ModuleType("funasr")
    module.AutoModel = FakeAutoModel  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "funasr", module)


def test_funasr_transcriber_loads_model_with_configured_model_and_device(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _install_fake_funasr(monkeypatch)
    transcriber = FunASRTranscriber(model_id="iic/SenseVoiceSmall", device="cuda:0", language="zh")

    transcriber.load()
    text = transcriber.transcribe(tmp_path / "utterance.wav")

    assert len(FakeAutoModel.instances) == 1
    model = FakeAutoModel.instances[0]
    assert model.init_kwargs == {"model": "iic/SenseVoiceSmall", "device": "cuda:0"}
    assert model.generate_calls == [
        ((), {"input": str(tmp_path / "utterance.wav"), "language": "zh"})
    ]
    assert text == " 你好世界 "


def test_funasr_transcriber_reuses_loaded_model_across_utterances(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _install_fake_funasr(monkeypatch)
    transcriber = FunASRTranscriber(model_id="m", device="cpu", language="auto")
    transcriber.load()

    transcriber.transcribe(tmp_path / "first.wav")
    transcriber.transcribe(tmp_path / "second.wav")

    assert len(FakeAutoModel.instances) == 1
    assert len(FakeAutoModel.instances[0].generate_calls) == 2


def test_funasr_transcriber_requires_load_before_transcription(tmp_path: Path) -> None:
    transcriber = FunASRTranscriber(model_id="m", device="cpu", language="auto")

    with pytest.raises(RuntimeError):
        transcriber.transcribe(tmp_path / "utterance.wav")


def test_funasr_transcriber_returns_empty_text_for_empty_model_result(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _install_fake_funasr(monkeypatch)

    class EmptyAutoModel(FakeAutoModel):
        def generate(self, *args: Any, **kwargs: Any) -> list[dict[str, str]]:
            return []

    module = sys.modules["funasr"]
    module.AutoModel = EmptyAutoModel  # type: ignore[attr-defined]
    transcriber = FunASRTranscriber(model_id="m", device="cpu", language="auto")
    transcriber.load()

    assert transcriber.transcribe(tmp_path / "utterance.wav") == ""
