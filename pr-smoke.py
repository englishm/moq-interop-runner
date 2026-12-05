#!/usr/bin/env python3
"""Smoke-test the registrations a PR adds or changes against reference peers.

For each changed registration and each of its client and relay roles, picks the
Docker counterparts that share a registered draft and passed the most tests in
the latest published run, runs the interop suite for each pair, and fails if:

  - no pair for a role passes a test, or
  - a client reports a draft that the two sides did not both register.

A client that reports no draft, a negotiated moq-lite, an image that cannot be
pulled or built, and individual test failures are warnings.

Usage:
  pr-smoke.py [--base REF] [--impl NAME]... [--stats FILE | --stats-ref REF]
              [--summary FILE] [--plan]
"""

import argparse
import importlib.util
import json
import os
import re
import subprocess
import sys
import time

ROOT = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location(
    "per_draft", os.path.join(ROOT, "report", "per-draft", "generate.py"))
pd = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pd)

TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}_\d{6}$")
PEERS = 2
MAX_IMPLS = 4
DEADLINE_S = 24 * 60
OTHER = {"client": "relay", "relay": "client"}


def drafts(entry):
    return {d for d in map(pd.draft_num, entry.get("draft_versions", [])) if d}


def docker_image(entry, role):
    return ((entry.get("roles", {}).get(role) or {}).get("docker") or {}).get("image", "")


def runnable(entry, role):
    """A client runs only in Docker; a relay in Docker or at an active remote endpoint."""
    r = entry.get("roles", {}).get(role)
    if r is None:
        return False
    if docker_image(entry, role):
        return True
    return role == "relay" and any(e.get("status", "active") != "inactive"
                                   for e in r.get("remote") or [])


def scores(stats):
    """Tests passed in one run, per (role, impl)."""
    s = {}
    for row in stats.get("rows", []):
        client, relay, passed = row[0], row[1], row[6]
        s[("client", client)] = s.get(("client", client), 0) + passed
        s[("relay", relay)] = s.get(("relay", relay), 0) + passed
    return s


def pick_peers(reg, impl, role, score, n=PEERS):
    """The n Docker counterparts sharing a draft with impl, most tests passed first."""
    other = OTHER[role]
    mine = drafts(reg[impl])
    cands = [(score.get((other, k), 0), k) for k, e in reg.items()
             if k != impl and docker_image(e, other) and drafts(e) & mine]
    cands = [c for c in cands if c[0] > 0]
    cands.sort(key=lambda c: (-c[0], c[1]))
    return [k for _, k in cands[:n]]


def latest_stats(ref):
    """(run id, stats) of the newest published run with a stats.json under ref."""
    out = subprocess.run(["git", "ls-tree", "--name-only", ref, "results/"],
                         cwd=ROOT, capture_output=True, text=True, check=True).stdout
    ids = sorted((os.path.basename(p) for p in out.split()
                  if TS_RE.match(os.path.basename(p))), reverse=True)
    for run_id in ids[:10]:
        r = subprocess.run(["git", "show", f"{ref}:results/{run_id}/stats.json"],
                           cwd=ROOT, capture_output=True, text=True)
        if r.returncode == 0:
            return run_id, json.loads(r.stdout)
    raise SystemExit(f"no stats.json in the newest runs under {ref}")


def changed_impls(base):
    out = subprocess.run([os.path.join(ROOT, "validate-registration.sh"), "--base", base,
                          "--list-changed"], cwd=ROOT, capture_output=True, text=True,
                         check=True).stdout
    return [line for line in out.splitlines() if line]


def plan(reg, impls, score):
    """[(impl, role, client, relay, docker_only)], warnings."""
    pairs, warnings = [], []
    for impl in impls:
        for role in ("client", "relay"):
            if role not in reg[impl].get("roles", {}):
                continue
            if not runnable(reg[impl], role):
                warnings.append(f"`{impl}` {role}: nothing runnable (no Docker image"
                                f"{' or active remote endpoint' if role == 'relay' else ''})")
                continue
            peers = pick_peers(reg, impl, role, score)
            if not peers:
                warnings.append(f"`{impl}` {role}: no reference {OTHER[role]} shares a draft "
                                "and passed a test in the latest run")
            for p in peers:
                if role == "client":
                    pairs.append((impl, role, impl, p, True))
                else:
                    pairs.append((impl, role, p, impl, False))
    return pairs, warnings


def prepare_images(reg, needed, run=subprocess.run):
    """Pull GHCR images and build adapter images, as the nightly does; return warnings."""
    warnings = []
    for impl, role in sorted(needed):
        d = (reg[impl]["roles"][role].get("docker") or {})
        image, build = d.get("image", ""), d.get("build") or {}
        if not image:
            continue
        if build.get("dockerfile", "").startswith("adapters/"):
            cmd = ["docker", "build", "-q", "-t", image, "-f", build["dockerfile"],
                   build["context"]]
        elif image.startswith("ghcr.io/"):
            cmd = ["docker", "pull", "-q", image]
        else:
            warnings.append(f"`{image}` ({impl} {role}): not on GHCR or an adapter, "
                            "so the nightly cannot pull it either")
            continue
        if run(cmd, cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.STDOUT).returncode:
            warnings.append(f"`{image}` ({impl} {role}): `{' '.join(cmd[:2])}` failed")
    return warnings


def run_pair(client, relay, docker_only):
    """Run one pair; return its results dir, or None if none was written."""
    base = os.path.join(ROOT, "results")
    before = set(os.listdir(base)) if os.path.isdir(base) else set()
    time.sleep(1)  # results dirs are named to the second
    cmd = [os.path.join(ROOT, "run-interop-tests.sh"), "--client", client, "--relay", relay]
    if docker_only:
        cmd.append("--docker-only")
    subprocess.run(cmd, cwd=ROOT)
    new = sorted(set(os.listdir(base)) - before) if os.path.isdir(base) else []
    return os.path.join(base, new[-1]) if new else None


def evaluate(reg, impl, role, runs):
    """errors, warnings, table rows for one (impl, role) given its runs."""
    errors, warnings, rows = [], [], []
    executed = passed = 0
    for run in runs:
        p, f, k = pd.counts(run)
        note = ""
        if run["status"] == "skip":
            warnings.append(f"`{run['client']}` → `{run['relay']}` {run['mode']}: "
                            f"{run['skip_reason'] or 'skipped'}")
            note = "skipped"
        else:
            executed += 1
            passed += p > 0
            common = set(run["common"])
            bad = [d for d in run["negotiated"] if d not in common]
            if bad:
                errors.append(f"`{run['client']}` → `{run['relay']}` {run['mode']}: reported "
                              f"draft-{bad[0]}, not one both register ({fmt(common)})")
                note = "draft not registered"
            elif run["lite"]:
                warnings.append(f"`{run['client']}` → `{run['relay']}` {run['mode']}: "
                                f"negotiated {', '.join(run['lite'])}")
                note = "moq-lite"
            elif not run["negotiated"]:
                warnings.append(f"`{run['client']}` → `{run['relay']}` {run['mode']}: "
                                "no negotiated draft reported")
                note = "draft not reported"
        reported = ", ".join(f"draft-{d}" for d in run["negotiated"]) or "—"
        rows.append(f"| {run['client']} | {run['relay']} | {run['mode']} | {reported} | "
                    f"{fmt(run['common'])} | {p} / {f} / {k} | {note} |")
    if executed and not passed:
        errors.append(f"`{impl}` {role}: no reference pair passed a test")
    elif not executed:
        warnings.append(f"`{impl}` {role}: no pair ran")
    return errors, warnings, rows


def fmt(ds):
    return ", ".join(f"draft-{d}" for d in sorted(ds)) or "none"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--base", default="origin/main")
    ap.add_argument("--impl", action="append", default=[])
    ap.add_argument("--stats", help="a stats.json instead of the latest published one")
    ap.add_argument("--stats-ref", default="origin/gh-pages")
    ap.add_argument("--summary", default=os.environ.get("GITHUB_STEP_SUMMARY", ""))
    ap.add_argument("--plan", action="store_true", help="print the pairs and exit")
    a = ap.parse_args()

    with open(os.path.join(ROOT, "implementations.json")) as f:
        reg = json.load(f)["implementations"]
    impls = [i for i in (a.impl or changed_impls(a.base)) if i in reg]
    out = ["## Smoke test", ""]
    if not impls:
        out.append("_No added or edited registrations._")
        return emit(out, a.summary, 0)
    if a.stats:
        run_id = os.path.basename(os.path.dirname(os.path.abspath(a.stats)))
        with open(a.stats) as f:
            stats = json.load(f)
    else:
        run_id, stats = latest_stats(a.stats_ref)
    skipped = impls[MAX_IMPLS:]
    impls = impls[:MAX_IMPLS]
    pairs, warnings = plan(reg, impls, scores(stats))
    if skipped:
        warnings.append(f"smoke-tested the first {MAX_IMPLS} changed registrations; "
                        f"not {', '.join(skipped)}")
    out += [f"Reference peers from the {run_id} run.", ""]
    out += [f"- `{c}` → `{r}`{' (Docker only)' if d else ''}" for _, _, c, r, d in pairs]
    if a.plan:
        out += ["", *(f"- ⚠️ {w}" for w in warnings)]
        return emit(out, a.summary, 0)

    needed = {(c, "client") for _, _, c, _, _ in pairs} | {(r, "relay") for _, _, _, r, _ in pairs}
    warnings += prepare_images(reg, needed)
    errors, rows, by_role = [], [], {}
    start = time.monotonic()
    for impl, role, client, relay, docker_only in pairs:
        if time.monotonic() - start > DEADLINE_S:
            warnings.append(f"`{client}` → `{relay}`: not run, past the {DEADLINE_S // 60}-minute budget")
            continue
        d = run_pair(client, relay, docker_only)
        if not d:
            warnings.append(f"`{client}` → `{relay}`: no results written")
            continue
        with open(os.path.join(d, "summary.json")) as f:
            summary = json.load(f)
        runs = [pd.make_run(r, pd.file_reader(d), "", reg, False) for r in summary.get("runs", [])]
        by_role.setdefault((impl, role), []).extend(runs)
    for (impl, role), runs in by_role.items():
        e, w, r = evaluate(reg, impl, role, runs)
        errors += e
        warnings += w
        rows += r
    out += ["", "| Client | Relay | Mode | Reported | Both register | Pass / fail / skip | |",
            "|---|---|---|---|---|---|---|", *rows, ""]
    out += [f"- ❌ {e}" for e in errors] + [f"- ⚠️ {w}" for w in warnings]
    out += ["", "❌ Smoke test failed." if errors else "✅ Smoke test passed."]
    return emit(out, a.summary, 1 if errors else 0)


def emit(lines, summary, code):
    text = "\n".join(lines) + "\n"
    sys.stdout.write(text)
    if summary and summary != "/dev/stdout":
        with open(summary, "a") as f:
            f.write(text)
    return code


if __name__ == "__main__":
    sys.exit(main())
