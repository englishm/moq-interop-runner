#!/usr/bin/env python3
"""Build the report site's landing, history and trends pages and their data.

  build.py stats RESULTS_DIR [--config FILE]
      write RESULTS_DIR/stats.json: one compact row per run.
  build.py backfill SITE_DIR [--git-dir DIR --ref REF] [--runner-repo DIR]
      write SITE_DIR/results/<ts>/stats.json for every published run lacking
      one; with --git-dir, read summaries and logs from REF instead of disk.
      Placement uses implementations.json as of each run, from --runner-repo's
      origin/main history when given.
  build.py trends SITE_DIR [--config FILE]
      write SITE_DIR/trends.json from the results/<ts>/stats.json of the six
      months before the newest run, marking the implementations FILE registers.
  build.py pages SITE_DIR --latest TS
      write SITE_DIR/index.html (TS's report.html with the site nav),
      history.html and trends.html.

See docs/decisions/005-report-site-structure.md.
"""

import argparse
import datetime
import html
import importlib.util
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
_spec = importlib.util.spec_from_file_location(
    "per_draft", os.path.join(HERE, "..", "per-draft", "generate.py"))
pd = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pd)

DRAFTS = [16, 18, 22]
TS_RE = re.compile(r"^\d{4}-\d{2}-\d{2}_\d{6}$")
BASIS = ["reported", "inferred", "confined", "unplaced"]
STATUS = ["pass", "fail", "timeout", "skip"]
TRENDS_DAYS = 183


def run_stats(run_id, summary, read_log, reg):
    """Compact per-run stats: dictionaries plus one row per run."""
    tests, rows = [], []
    index = {}
    for r in summary.get("runs", []):
        run = pd.make_run(r, read_log, "", reg, False)
        p, f, k = pd.counts(run)
        tp, tf = [], []
        for t in run["tests"]:
            i = index.setdefault(t["id"], len(tests))
            if i == len(tests):
                tests.append(t["id"])
            if t["status"] == "pass":
                tp.append(i)
            elif t["status"] == "fail":
                tf.append(i)
        rows.append([run["client"], run["relay"], run["mode"], run["draft"],
                     run["basis"], run["status"], p, f, k, tp, tf])
    return {"v": 1, "id": run_id, "timestamp": summary.get("timestamp", ""),
            "target": summary.get("target_version", ""), "tests": tests, "rows": rows}


def write_json(path, obj):
    with open(path, "w") as f:
        json.dump(obj, f, separators=(",", ":"))


class GitTree:
    """Read files under a ref through one git cat-file --batch process."""

    def __init__(self, git_dir, ref):
        self.git_dir = git_dir
        out = subprocess.run(["git", "-C", git_dir, "ls-tree", "-r", ref, "results/"],
                             capture_output=True, text=True, check=True).stdout
        self.oids = {}
        for line in out.splitlines():
            meta, path = line.split("\t", 1)
            self.oids[path] = meta.split()[2]
        self.proc = subprocess.Popen(["git", "-C", git_dir, "cat-file", "--batch"],
                                     stdin=subprocess.PIPE, stdout=subprocess.PIPE)

    def runs(self):
        return sorted({p.split("/")[1] for p in self.oids if p.endswith("/summary.json")})

    def read(self, path):
        oid = self.oids.get(path)
        if not oid:
            return None
        self.proc.stdin.write(oid.encode() + b"\n")
        self.proc.stdin.flush()
        header = self.proc.stdout.readline().split()
        if len(header) < 3:
            return None
        data = self.proc.stdout.read(int(header[2]))
        self.proc.stdout.read(1)
        return data.decode("utf-8", "replace")


class Registry:
    """implementations.json as of a run, from origin/main history, else one file."""

    def __init__(self, config, runner_repo=None):
        with open(config) as f:
            self.default = json.load(f)["implementations"]
        self.repo, self.cache = runner_repo, {}

    def at(self, run_id):
        if not self.repo:
            return self.default
        when = run_id[:10] + " " + run_id[11:13] + ":" + run_id[13:15]
        rev = subprocess.run(["git", "-C", self.repo, "rev-list", "-1", f"--before={when} +0000",
                              "origin/main", "--", "implementations.json"],
                             capture_output=True, text=True).stdout.strip()
        if not rev:
            return self.default
        if rev not in self.cache:
            out = subprocess.run(["git", "-C", self.repo, "show", f"{rev}:implementations.json"],
                                 capture_output=True, text=True).stdout
            try:
                self.cache[rev] = json.loads(out)["implementations"]
            except (ValueError, KeyError):
                self.cache[rev] = self.default
        return self.cache[rev]


def cmd_stats(a):
    with open(os.path.join(a.results_dir, "summary.json")) as f:
        summary = json.load(f)
    with open(a.config) as f:
        reg = json.load(f)["implementations"]
    run_id = os.path.basename(os.path.normpath(a.results_dir))
    write_json(os.path.join(a.results_dir, "stats.json"),
               run_stats(run_id, summary, pd.file_reader(a.results_dir), reg))


def cmd_backfill(a):
    reg = Registry(a.config, a.runner_repo)
    if a.git_dir:
        tree = GitTree(a.git_dir, a.ref)
        run_ids = tree.runs()
    else:
        base = os.path.join(a.site_dir, "results")
        run_ids = sorted(d for d in os.listdir(base)
                         if os.path.isfile(os.path.join(base, d, "summary.json")))
    done = 0
    for run_id in run_ids:
        out = os.path.join(a.site_dir, "results", run_id, "stats.json")
        if os.path.exists(out) and not a.force:
            continue
        if a.git_dir:
            summary = json.loads(tree.read(f"results/{run_id}/summary.json"))

            def read_log(name, run_id=run_id):
                text = tree.read(f"results/{run_id}/{name}")
                return text.splitlines() if text else []
        else:
            with open(os.path.join(a.site_dir, "results", run_id, "summary.json")) as f:
                summary = json.load(f)
            read_log = pd.file_reader(os.path.join(a.site_dir, "results", run_id))
        os.makedirs(os.path.dirname(out), exist_ok=True)
        write_json(out, run_stats(run_id, summary, read_log, reg.at(run_id)))
        done += 1
    print(f"backfill: {done} stats.json written", file=sys.stderr)


def cmd_trends(a):
    """Merge recent per-run stats into one dictionary-encoded trends.json."""
    base = os.path.join(a.site_dir, "results")
    with open(a.config) as f:
        registered = set(json.load(f)["implementations"])
    ids = sorted(d for d in os.listdir(base)
                 if TS_RE.match(d) and os.path.isfile(os.path.join(base, d, "stats.json")))
    if ids:
        newest = datetime.date.fromisoformat(ids[-1][:10])
        since = (newest - datetime.timedelta(days=TRENDS_DAYS)).isoformat()
        ids = [d for d in ids if d[:10] >= since]
    impls, modes, tests, runs = [], [], [], []
    idx = ({}, {}, {})

    def code(table, d, key):
        if key not in d:
            d[key] = len(table)
            table.append(key)
        return d[key]

    for run_id in ids:
        with open(os.path.join(base, run_id, "stats.json")) as f:
            st = json.load(f)
        tmap = [code(tests, idx[2], t) for t in st["tests"]]
        rows = []
        for c, r, m, d, b, s, p, fl, k, tp, tf in st["rows"]:
            rows.append([code(impls, idx[0], c), code(impls, idx[0], r), code(modes, idx[1], m),
                         d or 0, BASIS.index(b), STATUS.index(s) if s in STATUS else 1, p, fl, k,
                         [tmap[i] for i in tp], [tmap[i] for i in tf]])
        runs.append({"id": run_id, "target": st["target"], "rows": rows})
    write_json(os.path.join(a.site_dir, "trends.json"),
               {"v": 1, "impls": impls, "modes": modes, "tests": tests,
                "registered": [i for i, n in enumerate(impls) if n in registered],
                "basis": BASIS, "status": STATUS, "runs": runs})
    print(f"trends: {len(runs)} runs, {len(impls)} implementations, {len(tests)} test ids",
          file=sys.stderr)


NAV_CSS = """<style>
nav.site { display:flex; align-items:center; gap:.5rem; flex-wrap:wrap; margin:0 0 1rem; font-family:-apple-system,
  BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif; font-size:.9rem; }
nav.site a { background:#1e293b; color:#60a5fa; padding:.25rem .75rem; border-radius:999px;
  text-decoration:none; }
nav.site a.current { outline:1px solid #60a5fa; }
nav.site select { background:#1e293b; color:#60a5fa; border:none; border-radius:999px;
  padding:.25rem .6rem; font:inherit; }
</style>"""


def site_nav(current, root):
    return pd.navbar(DRAFTS, current, root, f"{root}per-draft/")


def cmd_pages(a):
    site, ts = a.site_dir, a.latest
    with open(os.path.join(site, "results", ts, "report.html"), encoding="utf-8") as f:
        report = f.read()
    # Relative links point into the run directory; fragment links stay on this page.
    report = re.sub(r'href="(?![#/]|\.\./|[a-z][a-z0-9+.-]*:)', f'href="results/{ts}/', report)
    report = report.replace("</head>", NAV_CSS + "</head>", 1)
    report = re.sub(r'href="(\.\./)+index\.html"', 'href="history.html"', report)
    # Inside the container, so the nav aligns with the content.
    report = re.sub(r'(<div class="container">)', lambda m: m.group(1) + site_nav("latest", ""),
                    report, count=1)
    with open(os.path.join(site, "index.html"), "w", encoding="utf-8") as f:
        f.write(report)

    runs = []
    base = os.path.join(site, "results")
    for rid in sorted(os.listdir(base), reverse=True):
        path = os.path.join(base, rid, "stats.json")
        if TS_RE.match(rid) and os.path.isfile(path):
            with open(path) as f:
                st = json.load(f)
            runs.append({"id": rid, "target": st["target"], "rows": st["rows"]})
    rows = []
    for run in runs:
        p = sum(r[6] for r in run["rows"])
        fl = sum(r[7] for r in run["rows"])
        ran = [r for r in run["rows"] if r[6] + r[7] > 0]
        impls = {r[0] for r in ran} | {r[1] for r in ran}
        cells = {(r[0], r[1]) for r in ran}
        rate = f"{100 * p / (p + fl):.0f}%" if p + fl else "–"
        rid = html.escape(run["id"])
        rows.append(f'<tr><td><a href="results/{rid}/report.html">{rid}</a></td>'
                    f'<td>{html.escape(run["target"])}</td><td class="n">{len(run["rows"])}</td>'
                    f'<td class="n">{p}</td><td class="n">{fl}</td><td class="n">{rate}</td>'
                    f'<td class="n">{len(impls)}</td><td class="n">{len(cells)}</td></tr>')
    body = ("<h1>Run History</h1>"
            f'<p class="meta">{len(runs)} published runs, newest first. Tests: passed and '
            "failed across all runs; a failed run with no TAP output counts as one failure. "
            "Implementations and cells count those with at least one test that ran.</p>"
            '<div class="scroll"><table class="stats"><thead><tr><th>Run</th><th>Target</th>'
            + "".join(f'<th class="n">{h}</th>'
                      for h in ("Runs", "Passed", "Failed", "Pass rate", "Impls", "Cells"))
            + f"</tr></thead><tbody>{''.join(rows)}</tbody></table></div>")
    with open(os.path.join(site, "history.html"), "w", encoding="utf-8") as f:
        f.write(pd.page("MoQT Interop History", pd.navbar(DRAFTS, "history", "", "per-draft/"), body))

    with open(os.path.join(HERE, "trends.html"), encoding="utf-8") as f:
        tpl = f.read()
    with open(os.path.join(site, "trends.html"), "w", encoding="utf-8") as f:
        f.write(tpl.replace("<!--NAV-->", pd.navbar(DRAFTS, "trends", "", "per-draft/"))
                .replace("/*CSS*/", pd.CSS))


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    cfg = os.path.join(HERE, "..", "..", "implementations.json")
    s = sub.add_parser("stats")
    s.add_argument("results_dir")
    s.add_argument("--config", default=cfg)
    s = sub.add_parser("backfill")
    s.add_argument("site_dir")
    s.add_argument("--git-dir")
    s.add_argument("--ref", default="origin/gh-pages")
    s.add_argument("--runner-repo")
    s.add_argument("--config", default=cfg)
    s.add_argument("--force", action="store_true")
    s = sub.add_parser("trends")
    s.add_argument("site_dir")
    s.add_argument("--config", default=cfg)
    s = sub.add_parser("pages")
    s.add_argument("site_dir")
    s.add_argument("--latest", required=True)
    a = ap.parse_args()
    {"stats": cmd_stats, "backfill": cmd_backfill, "trends": cmd_trends,
     "pages": cmd_pages}[a.cmd](a)


if __name__ == "__main__":
    main()
