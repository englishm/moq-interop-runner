#!/usr/bin/env python3
"""List the runner-owned images to rebuild.

Reads each build-images.yml target's source (repository and ref, from the
target or builds/<dir>/config.json) and image names. A target is stale when:

  - (default) its upstream ref now points at a commit that has no
    `<image>:<short sha>` tag on GHCR, for any of its images; or
  - (--changed-since REV) a file under its builds/<dir>/, other than
    Markdown, changed between REV and HEAD.

Targets built from the runner tree itself (no upstream ref) are rebuilt only
by --changed-since. A ref that no longer resolves is reported, not built.

Usage:
  stale-images.py [--changed-since REV] [--output FILE] [--summary FILE]

Writes `targets=[{"implementation": NAME}, ...]` to --output (a GitHub
Actions output file) and a markdown table to --summary.
"""

import argparse
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.abspath(__file__))
WORKFLOW = os.path.join(ROOT, ".github", "workflows", "build-images.yml")
HEX_RE = re.compile(r"^[0-9a-f]{7,40}$")


def parse_targets(text, root=ROOT):
    """{target: {"dir", "repo", "ref", "images"}} from build-images.yml."""
    targets, dirs, cur, section = {}, {}, [], None
    for line in text.splitlines():
        s = line.strip()
        if s == 'case "$IMPL" in':
            section = "config"
            continue
        if s == 'case "${{ inputs.implementation }}" in':
            section = "dirs"
            continue
        if s == "esac":
            section = None
            continue
        if section == "config":
            m = re.match(r"^([a-z0-9][a-z0-9|.-]*)\)$", s)
            if m:
                cur = m.group(1).split("|")
                for t in cur:
                    targets[t] = {"repo": "", "ref": "", "images": []}
                continue
            if s in (";;", "*)"):
                cur = []
                continue
            m = re.match(r'^REF="\$\{REF:-(.+)\}"$', s)
            if m:
                ref = m.group(1)
                j = re.match(r"^\$\(jq -r '\.default_ref' (\S+)\)$", ref)
                if j:
                    with open(os.path.join(root, j.group(1))) as f:
                        ref = json.load(f).get("default_ref") or ""
                for t in cur:
                    targets[t]["ref"] = ref
            m = re.search(r"--repo (\S+)", s)
            if m and "build_command=" in s:
                for t in cur:
                    targets[t]["repo"] = m.group(1)
            m = re.match(r"^echo 'images=(.+)' >> \"\$GITHUB_OUTPUT\"$", s)
            if m:
                for t in cur:
                    targets[t]["images"] = [e["ghcr"] for e in json.loads(m.group(1))]
        elif section == "dirs":
            m = re.match(r'^([a-z0-9][a-z0-9|.-]*)\)\s+IMPL_DIR="([^"]+)"', s)
            if m:
                for t in m.group(1).split("|"):
                    dirs[t] = m.group(2)
    for t, v in targets.items():
        v["dir"] = dirs.get(t, "")
        try:
            with open(os.path.join(root, v["dir"], "config.json")) as f:
                cfg = json.load(f)
        except (OSError, ValueError):
            cfg = {}
        v["repo"] = v["repo"] or cfg.get("repository") or ""
        v["ref"] = v["ref"] or cfg.get("default_ref") or ""
    return targets


def ls_remote(repo, ref):
    r = subprocess.run(["git", "ls-remote", repo, ref, f"{ref}^{{}}"],
                       capture_output=True, text=True, timeout=60)
    return r.stdout if r.returncode == 0 else ""


def resolve(repo, ref, lister=ls_remote):
    """The commit ref names in repo, or "" if it does not resolve."""
    if HEX_RE.match(ref):
        return ref
    refs = {}
    for line in lister(repo, ref).splitlines():
        sha, _, name = line.partition("\t")
        refs[name] = sha
    for name in (f"refs/tags/{ref}^{{}}", f"refs/tags/{ref}", f"refs/heads/{ref}"):
        if name in refs:
            return refs[name]
    return ""


def tag_exists(image, tag):
    r = subprocess.run(["docker", "manifest", "inspect", f"{image}:{tag}"],
                       capture_output=True, text=True, timeout=60)
    return r.returncode == 0


def stale_by_source(targets, lister=ls_remote, exists=tag_exists):
    """[(target, status)], status one of stale, current, runner, unresolved."""
    out = []
    for t, v in sorted(targets.items()):
        if not v["ref"] or not v["repo"]:
            out.append((t, "runner", ""))
            continue
        sha = resolve(v["repo"], v["ref"], lister)
        if not sha:
            out.append((t, "unresolved", ""))
            continue
        short = sha[:7]
        missing = [i for i in v["images"] if not exists(i, short)]
        out.append((t, "stale" if missing else "current", short))
    return out


def stale_by_change(targets, rev, root=ROOT):
    paths = subprocess.run(["git", "diff", "--name-only", rev, "HEAD", "--", "builds/"],
                           cwd=root, capture_output=True, text=True, check=True).stdout.split()
    out = []
    for t, v in sorted(targets.items()):
        changed = v["dir"] and any(p.startswith(v["dir"].rstrip("/") + "/")
                                   and not p.endswith(".md") for p in paths)
        out.append((t, "stale" if changed else "current", ""))
    return out


NOTE = {"stale": "rebuild", "current": "up to date",
        "runner": "built from this repo; rebuilt when its directory changes",
        "unresolved": "ref not found upstream"}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--changed-since", metavar="REV")
    ap.add_argument("--output", default="")
    ap.add_argument("--summary", default="")
    a = ap.parse_args()

    with open(WORKFLOW) as f:
        targets = parse_targets(f.read())
    rows = stale_by_change(targets, a.changed_since) if a.changed_since else stale_by_source(targets)
    stale = [{"implementation": t} for t, s, _ in rows if s == "stale"]

    lines = ["## Stale images", "",
             f"Changed since `{a.changed_since}`." if a.changed_since else
             "Upstream ref against the images' commit tags.", "",
             "| Target | Source | Commit | |", "|---|---|---|---|"]
    for t, s, short in rows:
        v = targets[t]
        src = f"{v['repo']} `{v['ref']}`" if v["ref"] else v["dir"]
        lines.append(f"| {t} | {src} | {short} | {NOTE[s]} |")
    text = "\n".join(lines) + "\n"
    sys.stdout.write(text)
    if a.summary:
        with open(a.summary, "a") as f:
            f.write(text)
    if a.output:
        with open(a.output, "a") as f:
            f.write(f"targets={json.dumps(stale)}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
