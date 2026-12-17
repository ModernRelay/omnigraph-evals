"""Omnigraph builds a trial can run, fetched on the host and cached.

An arm's `omnigraph` names a build:

- a release tag, stable or nightly (`v0.18.1`, `edge-20261215-b28cd8b`,
  `edge`): the release's `omnigraph-linux-<arch>` archive, checked against the
  release's own `.sha256`. A moving tag (`edge`) is fetched again when its
  checksum changes.
- `ci:<commit>`: the Linux build CI made of that commit, the
  `bench-binaries-<sha>` artifact of ModernRelay/omnigraph's bench-binaries
  workflow (pushes to main, `bench/**` branches and `v*` tags, and pull requests
  labelled `benchmark`; arm64 only; kept 90 days). Fetched with `gh`, checked
  against the artifact's digest.
- a host directory holding Linux `omnigraph` and `omnigraph-server` builds.

The agent class uploads the build into the trial, unless the base image
already holds that release. Builds are cached in ~/.cache/omnigraph-evals/builds
(or $OMNIGRAPH_EVALS_CACHE), one directory per digest that is never replaced,
under a lock. A process resolves each spec once, so every trial of a job runs
the same build even if a moving tag moves meanwhile, and the name a build is
installed under carries its digest, which each trial's agent/arm.json records.
"""

import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import tarfile
import tempfile
import threading
import urllib.request
import zipfile
from contextlib import contextmanager
from pathlib import Path

REPO = "ModernRelay/omnigraph"
BINARIES = ("omnigraph", "omnigraph-server")
CACHE = Path(os.environ.get("OMNIGRAPH_EVALS_CACHE") or Path.home() / ".cache/omnigraph-evals")
CI_ARCH = "arm64"  # the bench-binaries workflow builds only this


def kind(spec):
    """ "dir", "ci" or "release"."""
    if spec.startswith("ci:"):
        return "ci"
    if "/" in spec or spec.startswith((".", "~")) or Path(spec).is_dir():
        return "dir"
    return "release"


@contextmanager
def locked(name):
    CACHE.joinpath("builds").mkdir(parents=True, exist_ok=True)
    with open(CACHE / "builds" / f"{name}.lock", "w") as f:
        fcntl.flock(f, fcntl.LOCK_EX)
        yield CACHE / "builds" / name


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def complete(d, digest):
    """Whether a cached build is whole and is the one with this digest."""
    mark = d / ".digest"
    return mark.is_file() and mark.read_text() == digest and (d / "omnigraph").is_file()


def install(d, members, digest):
    """Put the binaries from `members` ({name: path}) in `d`, then mark it
    whole. `d` is named by the digest, so it only ever replaces a partial copy."""
    shutil.rmtree(d, ignore_errors=True)
    d.mkdir(parents=True)
    for name, path in members.items():
        shutil.copyfile(path, d / name)
        (d / name).chmod(0o755)
    (d / ".digest").write_text(digest)


def fetch_release(tag, arch):
    if not re.fullmatch(r"[\w.-]+", tag):
        raise ValueError(f"not a release tag: {tag}")
    base = f"https://github.com/{REPO}/releases/download/{tag}/omnigraph-linux-{arch}"
    try:
        with urllib.request.urlopen(base + ".sha256") as r:
            digest = r.read().decode().split()[0]
    except OSError as e:
        raise ValueError(f"no {REPO} release {tag} for linux-{arch}: {e}") from None
    with locked(f"{tag}-{arch}-{digest[:12]}") as d:
        if complete(d, digest):
            return digest, d
        with tempfile.TemporaryDirectory(dir=d.parent) as tmp:
            archive = Path(tmp) / "omnigraph.tar.gz"
            urllib.request.urlretrieve(base + ".tar.gz", archive)
            if sha256(archive) != digest:
                raise ValueError(f"{tag} linux-{arch}: the archive does not match its .sha256")
            with tarfile.open(archive) as t:
                t.extractall(tmp, members=[m for m in t if m.name in BINARIES], filter="data")
            install(d, {n: Path(tmp) / n for n in BINARIES if (Path(tmp) / n).is_file()}, digest)
        return digest, d


def gh(*args):
    r = subprocess.run(["gh", *args], capture_output=True, check=False, stdin=subprocess.DEVNULL)
    if r.returncode:
        raise ValueError(f"gh {' '.join(args)}: {r.stderr.decode().strip()}")
    return r.stdout


def fetch_ci(ref, arch):
    if arch != CI_ARCH:
        raise ValueError(f"CI builds are {CI_ARCH} only; this trial runs {arch}")
    sha = gh("api", f"repos/{REPO}/commits/{ref}", "--jq", ".sha").decode().strip()
    artifacts = json.loads(
        gh("api", f"repos/{REPO}/actions/artifacts?name=bench-binaries-{sha}", "--jq", ".artifacts")
    )
    live = [a for a in artifacts if not a["expired"]]
    if not live:
        raise ValueError(
            f"no CI build of {sha[:12]}: bench-binaries builds pushes to main, bench/** "
            "branches and v* tags, and pull requests labelled `benchmark`"
        )
    artifact = live[0]
    digest = artifact["digest"].removeprefix("sha256:")
    with locked(f"ci-{sha}-{digest[:12]}") as d:
        if complete(d, digest):
            return sha, d
        with tempfile.TemporaryDirectory(dir=d.parent) as tmp:
            archive = Path(tmp) / "artifact.zip"
            with open(archive, "wb") as f:
                r = subprocess.run(
                    ["gh", "api", f"repos/{REPO}/actions/artifacts/{artifact['id']}/zip"],
                    stdout=f,
                    stderr=subprocess.PIPE,
                    stdin=subprocess.DEVNULL,
                    check=False,
                )
            if r.returncode:
                raise ValueError(f"downloading {artifact['name']}: {r.stderr.decode().strip()}")
            if sha256(archive) != digest:
                raise ValueError(f"{artifact['name']} does not match its digest")
            members = {}
            with zipfile.ZipFile(archive) as z:
                for info in z.infolist():
                    name = Path(info.filename).name
                    if name in BINARIES and name not in members:
                        members[name] = Path(z.extract(info, tmp))
            if "omnigraph" not in members:
                raise ValueError(f"{artifact['name']} holds no omnigraph binary")
            install(d, members, digest)
        return sha, d


_resolved = {}  # (spec, arch): (name, directory), once per process
_resolving = threading.Lock()


def fetch(spec, arch):
    """(name, directory): the build `spec` names, as a directory of binaries on
    the host, and the name it is installed under in the trial (/opt/omnigraph),
    which carries its digest. Resolved once per process: every trial of a job
    gets the same build."""
    with _resolving:
        if (spec, arch) not in _resolved:
            _resolved[spec, arch] = resolve(spec, arch)
        return _resolved[spec, arch]


def resolve(spec, arch):
    if kind(spec) == "dir":
        d = Path(spec).expanduser()
        if not (d / "omnigraph").is_file():
            raise ValueError(f"arm omnigraph {spec} has no omnigraph binary")
        return "local", d
    if kind(spec) == "ci":
        sha, d = fetch_ci(spec.removeprefix("ci:"), arch)
        return f"ci-{sha[:12]}", d
    digest, d = fetch_release(spec, arch)
    return f"{spec}-{digest[:12]}", d
