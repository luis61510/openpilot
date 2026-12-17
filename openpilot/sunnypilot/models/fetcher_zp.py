"""
Copyright (c) 2026-, Zeph Leggett.

This file is part of zoompilot and is licensed under the MIT License.
See the LICENSE.md file in the root directory for more details.
"""
from __future__ import annotations

from openpilot.common.params import Params
from openpilot.sunnypilot.models.fetcher import ModelCache, ModelFetcher


class BigCatalogCache(ModelCache):
  """Expose the Chestnut catalog cache to the model manager."""

  def __init__(self, params: Params, suffix: str):
    super().__init__(params, suffix=suffix)

  def for_hardware(self, chestnut: bool, cached: dict | None = None) -> dict:
    # This build uses a Chestnut eGPU, not Jetlink. There is only one big-model
    # catalog, and it must always be the sunnypilot Chestnut manifest.
    if not chestnut:
      return {}
    if cached is None:
      cached, _ = super().get()
    return cached if isinstance(cached, dict) and cached.get("bundles") else {}


class ModelFetcherZP(ModelFetcher):
  """Use sunnypilot's Qualcomm and Chestnut catalogs directly.

  Jetlink catalog selection is intentionally not supported in this build:
  the connected accelerator is Chestnut, so the big-model list must come from
  ModelFetcher.MODEL_URL_CHESTNUT and ModelManager_ModelsCache_Chestnut.
  """

  def __init__(self, params: Params):
    super().__init__(params)
    self.big_cache = BigCatalogCache(params, self.MODEL_SOURCES["chestnut"][1])
    self.model_caches["chestnut"] = self.big_cache
