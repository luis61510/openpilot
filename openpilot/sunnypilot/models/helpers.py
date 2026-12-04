"""
Copyright (c) 2021-, Haibin Wen, sunnypilot, and a number of other contributors.

This file is part of sunnypilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.
"""

import hashlib
from pathlib import Path
import numpy as np

from openpilot.cereal import custom
from openpilot.common.file_chunker import get_chunk_name, get_manifest_path
from openpilot.common.params import Params
from openpilot.common.swaglog import cloudlog
from openpilot.common.hardware.hw import Paths
from openpilot.selfdrive.modeld.helpers import chestnut_compiled, chestnut_present, chestnut_warps_compiled, compiled_model_file

# Selector version required by the current official QCOM v26 and Chestnut v28 catalogs.
REQUIRED_JSON_VERSION = 21

CUSTOM_MODEL_PATH = Paths.model_root()
ModelManager = custom.ModelManagerSP

ACTIVE_BUNDLE_KEYS = {
  "qcom": "ModelManager_ActiveBundle",
  "chestnut": "ModelManager_ActiveBundleChestnut",
}
_LAST_VALIDATED_RAW: dict[str, dict | None] = {}


def _compute_hash(file_path: str) -> str | None:
  from openpilot.common.file_chunker import open_file_chunked
  try:
    with open_file_chunked(file_path) as file:
      return hashlib.file_digest(file, "sha256").hexdigest().lower()
  except OSError:
    return None


async def verify_file(file_path: str, expected_hash: str) -> bool:
  file_hash = _compute_hash(file_path)
  return file_hash == expected_hash.lower() if file_hash else False


def _verify_file(file_path: str, expected_hash: str) -> bool:
  file_hash = _compute_hash(file_path)
  return file_hash == expected_hash.lower() if file_hash else False


def is_bundle_version_compatible(bundle: dict) -> bool:
  """
  The official QCOM and Chestnut manifests specify minimum_selector_version.
  This selector accepts only the schema version implemented by this branch.
  """
  # Accept both cereal's camelCase representation and the source JSON's
  # snake_case key. The manifest itself uses minimum_selector_version.
  version = bundle.get("minimumSelectorVersion", bundle.get("minimum_selector_version", 0))
  try:
    return int(version) == REQUIRED_JSON_VERSION
  except (TypeError, ValueError):
    return False


def _bundle_artifacts(bundle: custom.ModelManagerSP.ModelBundle) -> list[tuple[str, str]]:
  artifacts = []
  for model in getattr(bundle, 'models', []) or []:
    for artifact in (getattr(model, 'metadata', None), getattr(model, 'artifact', None)):
      if artifact and getattr(artifact, 'fileName', None):
        sha256 = getattr(artifact.downloadUri, 'sha256', None)
        if sha256:
          artifacts.append((artifact.fileName, sha256))
        if len(artifact.chunks) > 0:
          for i, chunk in enumerate(artifact.chunks):
            chunk_name = get_chunk_name(artifact.fileName, i, len(artifact.chunks))
            if getattr(chunk, 'sha256', None):
              artifacts.append((chunk_name, chunk.sha256))
  return artifacts


def _artifact_loader_files(artifact, model_root: Path) -> list[tuple[Path, str]]:
  """Choose exactly the files the loader reads, rejecting paths outside model_root."""
  if not artifact.fileName:
    return []
  path = model_root / artifact.fileName
  if path.is_file():
    files = [(path, artifact.downloadUri.sha256)]
    paths = [path]
  else:
    count = len(artifact.chunks)
    if not 0 < count <= 1024:
      return []
    manifest = Path(get_manifest_path(path))
    try:
      if not manifest.resolve().is_relative_to(model_root):
        return []
      if int(manifest.read_text().strip()) != count:
        return []
    except (OSError, RuntimeError, ValueError):
      return []
    files = [(Path(get_chunk_name(path, i, count)), chunk.sha256) for i, chunk in enumerate(artifact.chunks)]
    paths = [manifest] + [file for file, _ in files]
  try:
    if not all(file.resolve().is_relative_to(model_root) for file in paths):
      return []
  except (OSError, RuntimeError, ValueError):
    return []
  return files if all(sha and file.is_file() and compiled_model_file(file) for file, sha in files) else []


def _bundle_is_valid_locally(bundle: custom.ModelManagerSP.ModelBundle) -> bool:
  model_root = Path(Paths.model_root()).resolve()
  if not bundle.models:
    return False
  for model in bundle.models:
    for artifact in (getattr(model, "metadata", None), model.artifact):
      if artifact is None or not getattr(artifact, "fileName", None):
        continue
      files = _artifact_loader_files(artifact, model_root)
      if not files or not all(_verify_file(str(file), sha) for file, sha in files):
        return False
  return True


def _bundle_needs_reset(active_bundle: custom.ModelManagerSP.ModelBundle, available_bundles: list[custom.ModelManagerSP.ModelBundle] | None) -> bool:
  if active_bundle is None:
    return False

  if available_bundles is not None:
    matching_bundle = None
    for bundle in available_bundles:
      if active_bundle.ref and bundle.ref:
        if active_bundle.ref == bundle.ref:
          matching_bundle = bundle
          break
      elif active_bundle.internalName == bundle.internalName:
        matching_bundle = bundle
        break

    if matching_bundle is None:
      return True
    if active_bundle.minimumSelectorVersion != matching_bundle.minimumSelectorVersion:
      return True
    if active_bundle.runner != matching_bundle.runner:
      return True
    if set(_bundle_artifacts(active_bundle)) != set(_bundle_artifacts(matching_bundle)):
      return True

  return not _bundle_is_valid_locally(active_bundle)


def _parse_active_bundle(raw_bundle) -> "custom.ModelManagerSP.ModelBundle | None":
  try:
    if isinstance(raw_bundle, dict) and raw_bundle and is_bundle_version_compatible(raw_bundle):
      return custom.ModelManagerSP.ModelBundle(**raw_bundle)
  except Exception:
    pass
  return None


def get_selected_bundle(params: Params | None = None, source: str = "qcom") -> "custom.ModelManagerSP.ModelBundle | None":
  params = params or Params()
  return _parse_active_bundle(params.get(ACTIVE_BUNDLE_KEYS[source]))


def selected_chestnut_compiled(params: Params | None = None) -> bool:
  """Selected Chestnut files + stock warps; empty/stale slot uses stock default.

  SHA verification belongs to bundle activation, not periodic UI/hardware checks.
  """
  bundle = get_selected_bundle(params, source="chestnut")
  if bundle is None:
    return chestnut_compiled()
  if not bundle.models:
    return False
  model_root = Path(Paths.model_root()).resolve()
  if not all(_artifact_loader_files(model.artifact, model_root) for model in bundle.models):
    return False
  return chestnut_warps_compiled()


def get_active_source(chestnut: bool | None = None, chestnut_active: bool | None = None,
                      chestnut_loading: bool | None = None, offroad: bool | None = None) -> str:
  if chestnut is None:
    chestnut = chestnut_present()
  state_valid = chestnut_active is not None or chestnut_loading is not None or offroad is not None
  big_active = chestnut and (not state_valid or chestnut_active or chestnut_loading or offroad)
  return "chestnut" if big_active else "qcom"


def get_active_bundle(params: Params | None = None, *, chestnut: bool | None = None) -> "custom.ModelManagerSP.ModelBundle | None":
  # no cross-slot fallback: an empty active slot means the hardware default, which
  # only stock modeld can run - modeld_v2 requires a real bundle
  params = params or Params()
  return get_selected_bundle(params, get_active_source(chestnut=chestnut))


def resolve_bundle_by_ref(
  ref: str, source_bundles: dict[str, list[custom.ModelManagerSP.ModelBundle]],
) -> "tuple[custom.ModelManagerSP.ModelBundle, str] | None":
  for source, bundles in source_bundles.items():
    for bundle in bundles:
      if bundle.ref == ref:
        return bundle, source
  return None


def _validate_active_bundle(params: Params, source: str, available_bundles: list[custom.ModelManagerSP.ModelBundle] | None = None) -> None:
  global _LAST_VALIDATED_RAW

  key = ACTIVE_BUNDLE_KEYS[source]
  raw_bundle = params.get(key)
  if not raw_bundle:
    return

  if _LAST_VALIDATED_RAW.get(key) == raw_bundle:
    return

  active_bundle = _parse_active_bundle(raw_bundle)
  if active_bundle is None or _bundle_needs_reset(active_bundle, available_bundles):
    cloudlog.warning(f"Active model bundle invalid for {source}; resetting to default")
    params.remove(key)
    _LAST_VALIDATED_RAW[key] = None
  else:
    _LAST_VALIDATED_RAW[key] = raw_bundle


def validate_active_bundles(params: Params, source_bundles: dict[str, list[custom.ModelManagerSP.ModelBundle]]) -> None:
  # an empty list means the fetch failed, not that the catalog dropped the bundle
  for source, bundles in source_bundles.items():
    _validate_active_bundle(params, source, bundles or None)
  get_active_model_runner(params, force_check=True)


def get_active_model_runner(params: Params | None = None, force_check: bool = False) -> int:
  params = params or Params()
  cached_runner_type = params.get("ModelRunnerTypeCache")

  # Runner is a cereal enum: snpe=0 and tinygrad=1. Treat unknown/stale cache
  # values (for example the old value 2) as invalid and derive the runner from
  # the active bundle instead of preventing either modeld process from starting.
  valid_runner_types = {
    custom.ModelManagerSP.Runner.snpe.raw,
    custom.ModelManagerSP.Runner.tinygrad.raw,
  }
  try:
    cached_runner_type = int(cached_runner_type) if cached_runner_type is not None else None
  except (TypeError, ValueError):
    cached_runner_type = None

  if cached_runner_type in valid_runner_types and not force_check:
    return cached_runner_type

  runner_type = custom.ModelManagerSP.Runner.stock
  if active_bundle := get_active_bundle(params):
    runner_type = active_bundle.runner.raw

  if cached_runner_type != runner_type:
    params.put("ModelRunnerTypeCache", int(runner_type), block=True)

  return runner_type


def get_driving_model(bundle):
  """Return the bundle's driving model by declared type, never by list position."""
  if bundle is None:
    return None
  return next((model for model in bundle.models if model.type == ModelManager.Model.Type.supercombo), None)


def _get_model():
  return get_driving_model(get_active_bundle())


# The following method(s) are modeld helper methods
def plan_x_idxs_helper(constants, plan, model_output) -> list[float]:
  # times at X_IDXS according to plan.
  LINE_T_IDXS = [np.nan] * constants.IDX_N
  LINE_T_IDXS[0] = 0.0
  plan_x = model_output['plan'][0, :, plan.POSITION][:, 0].tolist()
  for xidx in range(1, constants.IDX_N):
    tidx = 0
    # increment tidx until we find an element that's further away than the current xidx
    while tidx < constants.IDX_N - 1 and plan_x[tidx + 1] < constants.X_IDXS[xidx]:
      tidx += 1
    if tidx == constants.IDX_N - 1:
      # if the plan doesn't extend far enough, set plan_t to the max value (10s), then break
      LINE_T_IDXS[xidx] = constants.T_IDXS[constants.IDX_N - 1]
      break
    # interpolate to find `t` for the current xidx
    current_x_val = plan_x[tidx]
    next_x_val = plan_x[tidx + 1]
    p = (constants.X_IDXS[xidx] - current_x_val) / (next_x_val - current_x_val) if abs(
      next_x_val - current_x_val) > 1e-9 else float('nan')
    LINE_T_IDXS[xidx] = p * constants.T_IDXS[tidx + 1] + (1 - p) * constants.T_IDXS[tidx]
  return LINE_T_IDXS
