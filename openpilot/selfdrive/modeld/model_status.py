import time

from openpilot.common.params import Params


MODEL_LOAD_STAGES = {
  "MODEL LOAD": 1,
  "GPU INIT": 2,
  "GPU COMPILE": 3,
  "WARMUP": 4,
  "INFERENCE CHECK": 5,
  "INFERENCE RUN": 6,
}


def set_model_load_stage(params: Params, stage: str) -> None:
  """Publish a model lifecycle stage shared by Stock and Tinygrad runners."""
  if stage not in MODEL_LOAD_STAGES:
    raise ValueError(f"Unknown model load stage: {stage}")

  params.put("ModelLoadStage", stage)
  params.put("ModelLoadStageIndex", MODEL_LOAD_STAGES[stage])
  params.put("ModelLoadStageStart", time.monotonic())
  params.put("ModelLoadStatus", "LOADING")
  params.put("ModelInferenceStatus", "WAIT")


def set_model_load_error(params: Params, stage: str | None = None) -> None:
  """Publish a consistent, eight-second error state for either model runner."""
  current_stage = params.get("ModelLoadStage")
  error_stage = stage or current_stage or "MODEL LOAD"
  if error_stage not in MODEL_LOAD_STAGES:
    error_stage = current_stage if current_stage in MODEL_LOAD_STAGES else "MODEL LOAD"

  current_stage_start = params.get("ModelLoadStageStart") or 0.0
  error_started = current_stage_start if current_stage == error_stage and current_stage_start > 0 else time.monotonic()

  params.put("ModelLoadErrorStage", error_stage)
  params.put("ModelLoadErrorStageIndex", MODEL_LOAD_STAGES[error_stage])
  params.put("ModelLoadErrorStageStart", error_started)
  params.put("ModelLoadStage", error_stage)
  params.put("ModelLoadStageIndex", MODEL_LOAD_STAGES[error_stage])
  params.put("ModelLoadStatus", "ERROR")
  params.put("ModelInferenceStatus", "FAIL")
  params.put("ModelLoadErrorUntil", time.monotonic() + 8.0)


def set_model_load_ready(params: Params) -> None:
  """Mark the model ready only after the runner has produced valid output."""
  params.put("ModelLoadStatus", "READY")
  params.put("ModelInferenceStatus", "RUN")
