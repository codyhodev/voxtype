import os

import pytest

from voxtype.config import load_config
from voxtype.transcriber import FunASRTranscriber


@pytest.mark.skipif(
    os.environ.get("VOXTYPE_RUN_MODEL_SMOKE") != "1",
    reason="设置 VOXTYPE_RUN_MODEL_SMOKE=1 后运行真实 FunASR 模型加载冒烟检查",
)
def test_funasr_can_load_configured_model() -> None:
    config = load_config()
    transcriber = FunASRTranscriber(
        model_id=config.model,
        device=config.device,
        language=config.language,
    )

    transcriber.load()
