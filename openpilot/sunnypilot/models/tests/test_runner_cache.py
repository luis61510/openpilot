import unittest
from unittest.mock import Mock, patch

from openpilot.cereal import custom
from openpilot.sunnypilot.models import helpers


class TestModelRunnerCache(unittest.TestCase):
  def test_unknown_cached_runner_is_recomputed(self):
    params = Mock()
    params.get.return_value = 2
    bundle = Mock()
    bundle.runner.raw = custom.ModelManagerSP.Runner.tinygrad.raw

    with patch.object(helpers, "get_active_bundle", return_value=bundle):
      runner = helpers.get_active_model_runner(params)

    self.assertEqual(runner, custom.ModelManagerSP.Runner.tinygrad.raw)
    params.put.assert_called_once_with(
      "ModelRunnerTypeCache", custom.ModelManagerSP.Runner.tinygrad.raw, block=True
    )


if __name__ == "__main__":
  unittest.main()
