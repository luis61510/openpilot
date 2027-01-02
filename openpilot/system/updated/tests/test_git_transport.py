import json
import re
import subprocess
import unittest
from unittest.mock import patch
from urllib.parse import unquote

from openpilot.system.updated import git_transport as gt

SHA = "a" * 40
FORK = gt.FALLBACK_ORIGINS[0]


class FakeGit:
  """Small command() fake for transport tests; records network sources."""

  def __init__(self, origin=gt.ORIGIN, heads=None, api=None, ls_fail=False,
               fail_fetch=(), endpoint="application/x-git-upload-pack-advertisement"):
    self.origin = origin
    self.heads = heads or {}
    self.api = api or {}
    self.ls_fail = ls_fail
    self.fail_fetch = set(fail_fetch)
    self.endpoint = endpoint
    self.fetches = []
    self.fetch_head = None

  def __call__(self, args, cwd, timeout):
    if args[:2] == ["git", "check-ref-format"]:
      return args[-1]
    if args[:2] == ["git", "remote"]:
      return self.origin
    if "ls-remote" in args:
      if self.ls_fail:
        raise subprocess.TimeoutExpired("git", timeout)
      source = args[-1]
      if source == "origin":
        source = self.origin
      heads = self.heads.get(source)
      if heads is None:
        raise subprocess.CalledProcessError(1, args)
      return "\n".join(f"{sha}\trefs/heads/{name}" for name, sha in heads.items())
    if "fetch" in args:
      source = args[-2]
      self.fetches.append(source)
      if source in self.fail_fetch:
        raise subprocess.TimeoutExpired("git", timeout)
      self.fetch_head = SHA
      return ""
    if "rev-parse" in args:
      if "--is-shallow-repository" in args:
        return "true"
      return self.fetch_head or "b" * 40
    if "update-ref" in args:
      return ""
    if args[0] == "curl":
      url = args[-1]
      if "/info/refs?" in url:
        return self.endpoint
      match = re.match(r"https://api\.github\.com/repos/([^/]+/[^/]+)/branches/(.+)$", url)
      if match:
        key = (match.group(1), unquote(match.group(2)))
        if key not in self.api:
          raise subprocess.CalledProcessError(22, args)
        sha = self.api[key]
        return json.dumps({"name": key[1], "commit": {"sha": sha}})
    raise AssertionError(f"unexpected command: {args}")


class TestTransport(unittest.TestCase):
  @patch.object(gt, "command")
  def test_direct(self, cmd):
    cmd.side_effect = FakeGit(heads={gt.ORIGIN: {"opc4": SHA}})
    self.assertEqual(gt.remote_heads(".", "opc4"), {"opc4": SHA})

  @patch.object(gt, "command")
  def test_fork_branch_fallback(self, cmd):
    cmd.side_effect = FakeGit(heads={
      gt.ORIGIN: {"opc4": SHA},
      FORK: {"83066-max": SHA, "83066-60": "b" * 40},
    })
    self.assertEqual(gt.remote_heads(".", "83066-max"),
                     {"83066-max": SHA, "83066-60": "b" * 40})

  @patch.object(gt, "command")
  def test_api_after_timeout(self, cmd):
    repo = "luis61510/openpilot"
    cmd.side_effect = FakeGit(origin=FORK, ls_fail=True, api={(repo, "83066-max"): SHA})
    self.assertEqual(gt.remote_heads(".", "83066-max"), {"83066-max": SHA})

  @patch.object(gt, "command")
  def test_api_fork_fallback(self, cmd):
    cmd.side_effect = FakeGit(
      origin=gt.ORIGIN,
      heads={gt.ORIGIN: {"opc4": SHA}},
      ls_fail=True,
      api={("luis61510/openpilot", "83066-max"): SHA},
    )
    self.assertEqual(gt.remote_heads(".", "83066-max"), {"83066-max": SHA})

  @patch.object(gt, "command")
  def test_untrusted_head(self, cmd):
    repo = "luis61510/openpilot"
    cmd.side_effect = FakeGit(origin=FORK, ls_fail=True, api={(repo, "83066-max"): "bad"})
    with self.assertRaises(ValueError):
      gt.remote_heads(".", "83066-max")

  @patch.object(gt, "command")
  def test_custom_branch_uses_mirror(self, cmd):
    fake = FakeGit(origin=FORK, fail_fetch={"origin", gt.ORIGIN})
    cmd.side_effect = fake
    attempted = []
    gt.fetch_verified(".", "83066-max", SHA, attempted.append)
    self.assertIn(gt.MIRRORS[0] + FORK, fake.fetches)
    self.assertEqual(attempted[:3], [0, 1, 2])
    self.assertEqual(cmd.call_args_list[-1].args[0][-2:], ["refs/remotes/origin/83066-max", SHA])

  @patch.object(gt, "command")
  def test_no_mirror_for_other_origin(self, cmd):
    fake = FakeGit(origin="private", fail_fetch={"origin"})
    cmd.side_effect = fake
    with self.assertRaises(RuntimeError):
      gt.fetch_verified(".", "83066-max", SHA, lambda _: None)
    self.assertEqual(fake.fetches, ["origin"])

  @patch.object(gt, "command", return_value="text/html")
  def test_reject_proxy_landing_page(self, cmd):
    self.assertFalse(gt.git_endpoint_ready(".", gt.ORIGIN))
