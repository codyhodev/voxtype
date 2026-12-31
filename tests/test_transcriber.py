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


def test_funasr_transcriber_postprocesses_sensevoice_rich_tags(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _install_fake_funasr(monkeypatch)
    processed: list[str] = []

    class RichAutoModel(FakeAutoModel):
        def generate(self, *args: Any, **kwargs: Any) -> list[dict[str, str]]:
            return [{"text": "<|zh|><|NEUTRAL|><|Speech|><|woitn|>你好"}]

    def fake_postprocess(text: str) -> str:
        processed.append(text)
        return "你好"

    utils_module = ModuleType("funasr.utils")
    postprocess_module = ModuleType("funasr.utils.postprocess_utils")
    postprocess_module.rich_transcription_postprocess = fake_postprocess  # type: ignore[attr-defined]
    utils_module.postprocess_utils = postprocess_module  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "funasr.utils", utils_module)
    monkeypatch.setitem(sys.modules, "funasr.utils.postprocess_utils", postprocess_module)
    module = sys.modules["funasr"]
    module.AutoModel = RichAutoModel  # type: ignore[attr-defined]
    transcriber = FunASRTranscriber(model_id="m", device="cpu", language="auto")
    transcriber.load()

    assert transcriber.transcribe(tmp_path / "utterance.wav") == "你好"
    assert processed == ["<|zh|>你好"]


@pytest.mark.parametrize(
    "rich_tag",
    [
        "<|HAPPY|>",
        "<|SAD|>",
        "<|ANGRY|>",
        "<|FEARFUL|>",
        "<|DISGUSTED|>",
        "<|SURPRISED|>",
        "<|BGM|>",
        "<|Applause|>",
        "<|Laughter|>",
        "<|Cry|>",
        "<|Sneeze|>",
        "<|Cough|>",
    ],
)
def test_funasr_transcriber_does_not_turn_sensevoice_annotations_into_emoji(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, rich_tag: str
) -> None:
    import importlib

    real_postprocess = importlib.import_module(
        "funasr.utils.postprocess_utils"
    ).rich_transcription_postprocess
    _install_fake_funasr(monkeypatch)

    class AnnotatedAutoModel(FakeAutoModel):
        def generate(self, *args: Any, **kwargs: Any) -> list[dict[str, str]]:
            return [{"text": f"<|zh|>{rich_tag}<|Speech|><|woitn|>你好"}]

    utils_module = ModuleType("funasr.utils")
    postprocess_module = ModuleType("funasr.utils.postprocess_utils")
    postprocess_module.rich_transcription_postprocess = real_postprocess  # type: ignore[attr-defined]
    utils_module.postprocess_utils = postprocess_module  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "funasr.utils", utils_module)
    monkeypatch.setitem(sys.modules, "funasr.utils.postprocess_utils", postprocess_module)
    module = sys.modules["funasr"]
    module.AutoModel = AnnotatedAutoModel  # type: ignore[attr-defined]
    transcriber = FunASRTranscriber(model_id="m", device="cpu", language="auto")
    transcriber.load()

    assert transcriber.transcribe(tmp_path / "utterance.wav") == "你好"


def test_funasr_transcriber_treats_nospeech_as_empty(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    _install_fake_funasr(monkeypatch)

    class NoSpeechAutoModel(FakeAutoModel):
        def generate(self, *args: Any, **kwargs: Any) -> list[dict[str, str]]:
            return [{"text": "<|nospeech|><|Event_UNK|>"}]

    module = sys.modules["funasr"]
    module.AutoModel = NoSpeechAutoModel  # type: ignore[attr-defined]
    transcriber = FunASRTranscriber(model_id="m", device="cpu", language="auto")
    transcriber.load()

    assert transcriber.transcribe(tmp_path / "utterance.wav") == ""


def test_funasr_transcriber_reports_actionable_error_when_torch_is_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class MissingPyTorchFunASR(ModuleType):
        def __getattr__(self, name: str) -> Any:
            if name == "AutoModel":
                raise ModuleNotFoundError(
                    "FunASR requires PyTorch before using AutoModel.",
                    name="torch",
                )
            raise AttributeError(name)

    monkeypatch.setitem(sys.modules, "funasr", MissingPyTorchFunASR("funasr"))
    transcriber = FunASRTranscriber(model_id="m", device="cpu", language="auto")

    with pytest.raises(RuntimeError, match="缺少 PyTorch") as exc_info:
        transcriber.load()

    message = str(exc_info.value)
    assert "uv tool install --force './[cpu]'" in message
    assert "uv tool install --force './[cuda]'" in message
