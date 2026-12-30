import sys
from pathlib import Path
from types import ModuleType

import pytest

from voxtype.models import ModelScopeModelStore


def test_modelscope_store_downloads_requested_model_id(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    requested: list[str] = []
    downloaded_dir = tmp_path / "cached-model"

    def fake_snapshot_download(model_id: str) -> str:
        requested.append(model_id)
        return str(downloaded_dir)

    modelscope_module = ModuleType("modelscope")
    hub_module = ModuleType("modelscope.hub")
    snapshot_module = ModuleType("modelscope.hub.snapshot_download")
    snapshot_module.snapshot_download = fake_snapshot_download  # type: ignore[attr-defined]
    hub_module.snapshot_download = snapshot_module  # type: ignore[attr-defined]
    modelscope_module.hub = hub_module  # type: ignore[attr-defined]
    monkeypatch.setitem(sys.modules, "modelscope", modelscope_module)
    monkeypatch.setitem(sys.modules, "modelscope.hub", hub_module)
    monkeypatch.setitem(sys.modules, "modelscope.hub.snapshot_download", snapshot_module)

    result = ModelScopeModelStore().download("custom/model")

    assert requested == ["custom/model"]
    assert result == downloaded_dir
