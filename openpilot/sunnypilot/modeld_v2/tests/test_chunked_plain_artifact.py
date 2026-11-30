import os
import struct
import tempfile
from unittest import mock

from openpilot.common.file_chunker import chunk_file, get_chunk_name, get_chunk_targets
from openpilot.common.test import OpenpilotTestCase
from openpilot.sunnypilot.modeld_v2 import helpers


class TestChunkedPlainArtifact(OpenpilotTestCase):
  def test_chunked_plain_artifact_is_detected_and_parsed(self):
    with tempfile.TemporaryDirectory() as directory:
      path = os.path.join(directory, "non_default_big_tinygrad.pkl")
      helpers.write_bundle(path, {}, {"marker": "chunked-big-model"})
      targets = get_chunk_targets(path, os.path.getsize(path))
      chunk_file(path, targets)

      self.assertFalse(os.path.exists(path))
      self.assertTrue(helpers.is_plain_artifact(path))
      parts, extras = helpers.read_parts(path)
      self.assertEqual(parts, {})
      self.assertEqual(extras["marker"], "chunked-big-model")
      loaded = helpers.load_compatible_model(path, cache=False)
      self.assertEqual(loaded["marker"], "chunked-big-model")

  def test_chunk_cache_identity_tracks_each_chunk(self):
    with tempfile.TemporaryDirectory() as directory:
      path = os.path.join(directory, "non_default_big_tinygrad.pkl")
      helpers.write_bundle(path, {}, {"marker": "chunked-big-model"})
      targets = get_chunk_targets(path, os.path.getsize(path))
      chunk_file(path, targets)
      chunk_path = get_chunk_name(path, 0, len(targets) - 1)

      with mock.patch.object(helpers, "tinygrad_identity", return_value="test-tinygrad"):
        key = helpers._cache_key(path, None)
        with open(path + ".cache", "wb") as cache:
          cache.write(struct.pack("<Q", len(key)) + key)
        self.assertTrue(helpers.cache_is_fresh(path))

        stat = os.stat(chunk_path)
        os.utime(chunk_path, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000))
        self.assertFalse(helpers.cache_is_fresh(path))
