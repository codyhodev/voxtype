from pathlib import Path
from typing import Protocol


class ModelStore(Protocol):
    def download(self, model_id: str) -> Path: ...


class ModelScopeModelStore:
    def download(self, model_id: str) -> Path:
        from modelscope.hub.snapshot_download import snapshot_download  # type: ignore[import-untyped]

        return Path(snapshot_download(model_id))
