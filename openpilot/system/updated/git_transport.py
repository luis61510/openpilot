"""Public opc4 transport. Mirrors supply objects, never the trusted branch head."""
import json
import os
import re
import subprocess
import sys
from urllib.parse import quote

ORIGIN = "https://github.com/83066/openpilot.git"
# Development branches live in the fork, while release/opc4 branches stay in
# the upstream update repository. A C4 may still have origin=83066 even when
# running one of these branches, so both repositories are valid update sources.
FALLBACK_ORIGINS = ("https://github.com/luis61510/openpilot.git",)
KNOWN_ORIGINS = (ORIGIN, *FALLBACK_ORIGINS)
MIRRORS = ("https://hk.gh-proxy.com/", "https://gh-proxy.com/", "https://ghfast.top/", "https://ghproxy.net/")
SHA = re.compile(r"[0-9a-f]{40}")
ENV = {"GIT_TERMINAL_PROMPT": "0", "GIT_LFS_SKIP_SMUDGE": "1"}
SHALLOW_FETCH_TIMEOUT = 45
FULL_FETCH_TIMEOUT = 120


def command(args, cwd, timeout):
  # A timed-out git process can leave git-remote-https running. On AGNOS
  # give network git commands their own deadline covering the entire child group.
  if any(op in args for op in ("ls-remote", "fetch")) and sys.platform == "linux" and os.path.exists("/usr/bin/timeout"):
    args = ["/usr/bin/timeout", "-k", "2", str(max(1, timeout - 2)), *args]
  return subprocess.run(args, cwd=cwd, env={**os.environ, **ENV}, timeout=timeout, check=True,
                        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True).stdout.strip()


def github_repo(url):
  """Return ``owner/repo`` for a GitHub URL, or None for non-GitHub remotes."""
  match = re.match(r"^(?:https?://|ssh://git@|git@)github\.com[/:]([^/]+)/([^/]+?)(?:\.git)?/?$", url.strip())
  return f"{match.group(1)}/{match.group(2)}" if match else None


def _url_key(url):
  return url.strip().rstrip("/").removesuffix(".git")


def origin_url(cwd):
  return command(["git", "remote", "get-url", "origin"], cwd, 4).rstrip("/")


def public_origin(cwd):
  try:
    return github_repo(origin_url(cwd)) in {github_repo(url) for url in KNOWN_ORIGINS}
  except subprocess.SubprocessError:
    return False


def candidate_origins(cwd):
  """Origins to try, in order, without implicitly cross-fetching private remotes."""
  actual = None
  try:
    actual = origin_url(cwd)
  except subprocess.SubprocessError:
    pass

  urls = []
  if actual:
    urls.append(actual)
    # Only known public repositories get cross-repository fallbacks. An
    # unrelated/private origin must never be redirected to the public mirror.
    if github_repo(actual) in {github_repo(url) for url in KNOWN_ORIGINS}:
      urls.extend(KNOWN_ORIGINS)
  else:
    urls.extend(KNOWN_ORIGINS)

  result = []
  seen = set()
  for url in urls:
    key = _url_key(url)
    if key and key not in seen:
      seen.add(key)
      result.append(url)
  return result


def _api_head(cwd, repo, target):
  api = f"https://api.github.com/repos/{repo}/branches/" + quote(target, safe="")
  raw = command(["curl", "-q", "-fsS", "--connect-timeout", "4", "--max-time", "8", api], cwd, 10)
  data = json.loads(raw)
  sha = data["commit"]["sha"]
  if data["name"] != target or not SHA.fullmatch(sha):
    raise ValueError("Invalid GitHub branch response")
  return sha


def remote_heads(cwd, target):
  command(["git", "check-ref-format", "--branch", target], cwd, 4)
  urls = candidate_origins(cwd)
  origin_failed = False

  # A reachable origin gives the full branch list for the target picker. If
  # the target is a development branch absent from origin, check the known
  # fork too before falling back to API calls.
  for index, url in enumerate(urls):
    if index and origin_failed:
      break
    try:
      source = "origin" if index == 0 else url
      out = command(["git", "-c", "protocol.version=2", "ls-remote", "--heads", source], cwd, 9)
      heads = {}
      for line in out.splitlines():
        sha, _, ref = line.partition("\t")
        if SHA.fullmatch(sha) and ref.startswith("refs/heads/"):
          heads[ref[11:]] = sha
      if target in heads:
        return heads
    except subprocess.SubprocessError:
      if index == 0:
        origin_failed = True

  # Independent GitHub endpoint when Git smart HTTP is blocked or the branch
  # lives in another trusted repository. The returned head is the trust anchor;
  # mirrors are only used later to download that exact object.
  for url in urls:
    repo = github_repo(url)
    if repo is None:
      continue
    try:
      return {target: _api_head(cwd, repo, target)}
    except subprocess.SubprocessError:
      continue
  raise ValueError("Remote branch unavailable")


def git_endpoint_ready(cwd, url):
  # git lowSpeedTime does not bound a stalled TCP/TLS handshake.
  try:
    kind = command(["curl", "-q", "-fsS", "--connect-timeout", "4", "--max-time", "6",
                    "-o", os.devnull, "-w", "%{content_type}", url + "/info/refs?service=git-upload-pack"], cwd, 7)
    return kind.split(";")[0].lower() == "application/x-git-upload-pack-advertisement"
  except subprocess.SubprocessError:
    return False


def fetch_verified(cwd, branch, expected, progress):
  if not SHA.fullmatch(expected):
    raise ValueError("Missing verified branch head")
  command(["git", "check-ref-format", "--branch", branch], cwd, 4)
  urls = candidate_origins(cwd)
  actual = urls[0] if urls else ""
  sources = []
  if actual:
    sources.append(("origin", actual))
  for url in urls:
    if _url_key(url) != _url_key(actual):
      sources.append((url, url))

  # Mirrors are allowed for known public repositories and every branch, not
  # only the upstream opc4 branch. 83066-max/83066-60 are development branches
  # and need the same fallback as releases on networks where GitHub is blocked.
  known_repos = {github_repo(url) for url in KNOWN_ORIGINS}
  known_fallback = not actual or github_repo(actual) in known_repos
  mirror_origins = [actual] if actual and github_repo(actual) in known_repos else []
  if known_fallback:
    mirror_origins.extend(url for url in KNOWN_ORIGINS if _url_key(url) != _url_key(actual))
  seen = {_url_key(source) for source, _ in sources}
  for url in mirror_origins:
    key = _url_key(url)
    if key in seen:
      continue
    seen.add(key)
    for prefix in MIRRORS:
      mirror = prefix + url
      sources.append((mirror, mirror))

  shallow = command(["git", "rev-parse", "--is-shallow-repository"], cwd, 4) == "true"
  failures = []
  for index, (source, endpoint) in enumerate(sources):
    progress(index)
    if len(sources) > 1 and not git_endpoint_ready(cwd, endpoint):
      failures.append(f"{index}: Git endpoint unavailable")
      continue
    args = ["git", "-c", "http.lowSpeedLimit=16384", "-c", "http.lowSpeedTime=8",
            "-c", "fetch.fsckObjects=true", "-c", "protocol.version=2"]
    if index:
      args += ["-c", "credential.helper=", "-c", "http.extraHeader=", "-c", "http.followRedirects=false"]
    args += ["fetch", "--no-tags", "--no-recurse-submodules"]
    if shallow:
      args.append("--depth=1")
    fetch_timeout = SHALLOW_FETCH_TIMEOUT if shallow else FULL_FETCH_TIMEOUT
    try:
      command(args + [source, "refs/heads/" + branch], cwd, fetch_timeout)
      got = command(["git", "rev-parse", "--verify", "FETCH_HEAD^{commit}"], cwd, 5)
      if got != expected:
        failures.append(f"{index}: stale or inconsistent")
        continue
      command(["git", "update-ref", "refs/remotes/origin/" + branch, expected], cwd, 5)
      return
    except subprocess.SubprocessError as exc:
      failures.append(f"{index}: {type(exc).__name__}")
  raise RuntimeError("Update download failed: " + ", ".join(failures))
