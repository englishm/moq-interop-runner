#!/usr/bin/env python3
"""Render per-draft interop matrices from a run-interop-tests.sh results dir.

Usage:
  report/per-draft/generate.py RESULTS_DIR [--pinned DIR]... [--out DIR]
                               [--drafts 16,18,22] [--config implementations.json]
                               [--log-base URL] [--site-root HREF]

Writes OUT/index.html (client x relay matrix with a draft dropdown; ?draft=NN
selects one draft), OUT/draft-NN.html (redirects to it), OUT/open-relays.html
(public endpoints, all drafts) and OUT/data.json. Default OUT is
RESULTS_DIR/per-draft. See docs/decisions/004-per-draft-view.md.

A run is placed at draft D when:
  confined    it comes from a --pinned results dir with pinned_draft D;
  reported    its client reported negotiating only D (TAP YAML moqt_version,
              negotiated_version or negotiated: moq-transport-NN);
  inferred    it reported nothing and D is the only draft both sides register
              (a remote endpoint's draft_version replaces the relay's list).
Other runs are unplaced. Runs that negotiated moq-lite are never placed.
"""

import argparse
import html
import json
import os
import re
import sys
from datetime import datetime, timezone

PREFIX_RE = re.compile(r"^([A-Za-z0-9._-]+)\s+\|\s?(.*)$")
TEST_RE = re.compile(
    r"^(not\s+)?ok\b(?:\s+\d+)?(?:\s*-\s*|\s+)?(.*?)"
    r"(?:\s+#\s*(SKIP|TODO)\b\s*(.*))?$", re.IGNORECASE)
VERSION_RES = (
    re.compile(r"^\s*moqt_version:\s*\"?moqt-(\d+)\"?\s*$"),
    re.compile(r"^\s*negotiated_version:\s*\"?draft-(\d+)\"?\s*$"),
    re.compile(r"^\s*negotiated:\s*\"?moq-transport-(\d+)\"?\s*$"),
)
LITE_RE = re.compile(r"^\s*negotiated:\s*\"?(moq-lite-[0-9a-z]+)\"?\s*$")
MESSAGE_RE = re.compile(r"^\s*(?:message|error|outcome):\s*(.*)$")
DRAFT_RE = re.compile(r"^draft-(\d+)$")
URL_RE = re.compile(r"^\s+URL:\s+(\S+)")


def draft_num(v):
    m = DRAFT_RE.match(v or "")
    return int(m.group(1)) if m else None


def file_reader(results_dir):
    """Return read_log(name) -> lines of RESULTS_DIR/name, or [] if missing."""
    def read_log(name):
        try:
            with open(os.path.join(results_dir, name), encoding="utf-8", errors="replace") as f:
                return f.read().splitlines()
        except FileNotFoundError:
            return []
    return read_log


def client_lines(lines):
    """Yield the test client's lines from a run log, dropping relay output."""
    for line in lines:
        m = PREFIX_RE.match(line)
        if m:
            if m.group(1).startswith("relay"):
                continue
            line = m.group(2)
        yield line


def parse_log(lines):
    """Return (tests, negotiated drafts, moq-lite names) from one run log."""
    tests, negotiated, lite = [], set(), set()
    cur, in_yaml = None, False
    for line in client_lines(lines):
        s = line.strip()
        if in_yaml and not line[:1].isspace() and re.match(r"(not\s+)?ok\b", s):
            in_yaml = False
        if in_yaml:
            if s == "...":
                in_yaml = False
                continue
            m = LITE_RE.match(line)
            if m:
                lite.add(m.group(1))
            for rx in VERSION_RES:
                m = rx.match(line)
                if m:
                    negotiated.add(int(m.group(1)))
            m = MESSAGE_RE.match(line)
            if m and cur is not None and "message" not in cur:
                cur["message"] = m.group(1).strip().strip('"')[:200]
            continue
        if s == "---" and cur is not None:
            in_yaml = True
            continue
        if line.startswith("    ") or not (s.startswith("ok") or s.startswith("not ok")):
            continue
        m = TEST_RE.match(s)
        if not m or not m.group(2).strip():
            continue
        directive = (m.group(3) or "").upper()
        if directive == "SKIP":
            status = "skip"
        elif m.group(1) and directive != "TODO":
            status = "fail"
        else:
            status = "pass"
        cur = {"id": m.group(2).strip(), "status": status}
        if directive == "SKIP" and m.group(4):
            cur["message"] = m.group(4).strip()[:200]
        tests.append(cur)
    return tests, sorted(negotiated), sorted(lite)


def counts(run):
    """passed, failed, skipped; a failed run with no TAP results counts one failure."""
    p = sum(t["status"] == "pass" for t in run["tests"])
    f = sum(t["status"] == "fail" for t in run["tests"])
    k = sum(t["status"] == "skip" for t in run["tests"])
    if run["status"] in ("fail", "timeout") and p + f == 0:
        f = 1
    return p, f, k


def registered_drafts(reg, impl, relay_target=None):
    entry = reg.get(impl, {})
    if relay_target:
        for e in entry.get("roles", {}).get("relay", {}).get("remote", []) or []:
            if e.get("url") == relay_target and e.get("draft_version"):
                return {draft_num(e["draft_version"])}
    return {d for d in map(draft_num, entry.get("draft_versions", [])) if d}


def transport_of(mode, lines, docker_url=""):
    """quic, webtransport or "" from the mode, the URL make test printed, else the
    URL make test would pass (docker_url)."""
    for t in ("quic", "webtransport"):
        if mode.replace("-skip", "").endswith(t):
            return t
    for line in lines[:40]:
        m = URL_RE.match(line)
        if m:
            return "quic" if m.group(1).startswith("moqt://") else "webtransport"
    if docker_url:
        return "quic" if docker_url.startswith("moqt://") else "webtransport"
    return ""


def make_run(r, read_log, log_base, reg, pinned):
    mode = r.get("mode", "")
    log = f"{r['client']}_to_{r['relay']}_{mode}.log"
    lines = [] if r.get("status") == "skip" else read_log(log)
    tests, negotiated, lite = parse_log(lines)
    remote = mode.startswith("remote")
    common = registered_drafts(reg, r["client"]) & registered_drafts(
        reg, r["relay"], r.get("target") if remote else None)
    run = {
        "client": r["client"], "relay": r["relay"], "mode": mode,
        "source": "remote" if remote else "docker",
        "target": r.get("target", ""), "status": r.get("status", ""),
        "predicted": draft_num(r.get("version")), "negotiated": negotiated,
        "lite": lite, "common": sorted(common), "tests": tests,
        "skip_reason": r.get("skip_reason", ""),
        "transport": transport_of(mode, lines, "" if remote else (
            reg.get(r["relay"], {}).get("roles", {}).get("relay", {}).get("docker", {}) or {}
        ).get("url") or "https://relay:4443"),
        "log": "" if r.get("status") == "skip" else f"{log_base.rstrip('/')}/{log}",
    }
    if pinned:
        d = r.get("pinned_draft")
        run["confined"] = r.get("confined", "none")
        if d is None:
            run.update(draft=None, basis="unplaced", reason="neither side could be confined")
        elif lite or (negotiated and negotiated != [d]):
            run.update(draft=None, basis="unplaced", reason=f"pinned to {d}, reported {negotiated or lite}")
        else:
            run.update(draft=d, basis="confined")
    elif lite:
        run.update(draft=None, basis="unplaced", reason="negotiated " + ", ".join(lite))
    elif len(negotiated) == 1:
        run.update(draft=negotiated[0], basis="reported")
    elif negotiated:
        run.update(draft=None, basis="unplaced", reason=f"reported several drafts {negotiated}")
    elif len(common) == 1:
        run.update(draft=next(iter(common)), basis="inferred")
    else:
        why = "no shared registered draft" if not common else \
            f"no reported version; pair shares drafts {sorted(common)}"
        run.update(draft=None, basis="unplaced", reason=why)
    return run


def build_model(results_dir, pinned_dirs, reg, log_base, out):
    with open(os.path.join(results_dir, "summary.json")) as f:
        summary = json.load(f)
    runs = [make_run(r, file_reader(results_dir), log_base, reg, False)
            for r in summary.get("runs", [])]
    for pdir in pinned_dirs:
        with open(os.path.join(pdir, "summary.json")) as f:
            ps = json.load(f)
        base = os.path.relpath(pdir, out)
        runs += [make_run(r, file_reader(pdir), base, reg, True) for r in ps.get("runs", [])]
    return {
        "generated": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "run": {"id": os.path.basename(os.path.normpath(results_dir)),
                "timestamp": summary.get("timestamp", ""),
                "target_version": summary.get("target_version", "")},
        "runs": runs,
    }


CSS = """
:root { --pass:#22c55e; --partial:#eab308; --fail:#ef4444; --bg:#0f172a; --card:#1e293b;
  --text:#f1f5f9; --muted:#94a3b8; --link:#60a5fa; --line:#334155; --frame:#c084fc; }
* { box-sizing:border-box; margin:0; padding:0; }
body { font-family:-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,sans-serif; background:var(--bg);
  color:var(--text); padding:2rem 16px; line-height:1.5; }
.container { max-width:none; }
h1 { margin-bottom:.25rem; } h2 { margin:2rem 0 .75rem; color:var(--muted); font-size:1rem;
  text-transform:uppercase; letter-spacing:.05em; }
.meta, .legend { color:var(--muted); font-size:.875rem; margin-bottom:1rem; }
a { color:var(--link); text-decoration:none; } a:hover { text-decoration:underline; }
nav { margin:1rem 0; display:flex; gap:.5rem; flex-wrap:wrap; align-items:center; }
nav select { background:var(--card); color:var(--link); border:none; border-radius:999px;
  padding:.25rem .6rem; font:inherit; }
nav select.current { outline:1px solid var(--link); }
nav a { background:var(--card); padding:.25rem .75rem; border-radius:999px; }
nav a.current { outline:1px solid var(--link); }
table { border-collapse:collapse; font-size:.8rem; }
th, td { border:1px solid var(--line); padding:.3rem .4rem; vertical-align:top; }
th { background:var(--card); position:sticky; top:0; }
thead th { vertical-align:middle; }
thead th.relay { width:1px; text-align:center; font-size:.9rem; font-weight:700; }
td.client { white-space:nowrap; font-size:.9rem; font-weight:700; background:var(--card);
  text-align:center; vertical-align:middle; }
td.cell { position:relative; }
td.cell.badged { padding-right:1.55rem; }
td.cell.badged .pills { min-height:1.9rem; }
td.cell.tall .pills { min-height:3.4rem; }
.pills { display:grid; grid-template-columns:auto auto; gap:3px .35rem; align-items:center;
  justify-items:stretch; justify-content:center; align-content:start; }
.trow { display:contents; }
.trow.off { display:none; }
.slot { display:flex; gap:.25rem; }
.run { display:flex; flex:1; }
.slot.docker { grid-column:1; } .slot.relay { grid-column:2; }
.pill { display:flex; flex:1; min-width:4.4rem; align-items:stretch; border-radius:4px; overflow:hidden;
  white-space:nowrap; color:#0f172a; font-variant-numeric:tabular-nums; border:1px solid transparent;
  line-height:1.6; }
.pill .tp { color:#000; font-size:.7rem; font-weight:800; padding:0 .1rem 0 .4rem;
  display:flex; align-items:center; }
.pill .fr { flex:1; text-align:right; padding:0 .4rem 0 .3rem; color:#1e293b; font-weight:500; }
.pill.pass { background:var(--pass); } .pill.partial { background:var(--partial); }
.pill.fail { background:var(--fail); }
.pill.skip, .pill.none { background:var(--line); }
.pill.skip .tp, .pill.skip .fr, .pill.none .tp, .pill.none .fr { color:var(--muted); }
.pill.inferred { border:1.5px dashed #e2e8f0; }
.pill.relay { outline:1.5px solid var(--frame); outline-offset:1px; }
.pill .b { font-size:.65rem; margin-left:.2rem; }
.badge { position:absolute; top:3px; bottom:3px; right:3px; width:1rem; writing-mode:vertical-rl;
  display:flex; align-items:center; justify-content:center; font-size:.62rem; font-weight:700;
  line-height:1; background:#35597a; color:#e2e8f0; border-radius:3px; white-space:nowrap; }
.badge.mismatch { border:1.5px solid var(--fail); color:#fecaca; }
.badge:empty { display:none; }
.legend-line .badge { position:static; writing-mode:horizontal-tb; width:auto; display:inline-flex;
  padding:.1rem .3rem; font-size:.7rem; }
.off-draft { display:none; }
body:not(.show-inferred) .inferred-run { display:none; }
body:not(.show-remote) .remote-run, body:not(.show-remote) .slot.relay { display:none; }
.hidden-line { display:none; }
.toggles { display:flex; gap:1.25rem; flex-wrap:wrap; margin-bottom:.75rem; }
label { color:var(--muted); font-size:.875rem; }
.legend-line { display:flex; flex-wrap:wrap; align-items:center; gap:.25rem .9rem; margin-bottom:1rem;
  font-size:.8rem; color:var(--muted); }
.legend-line > span { display:inline-flex; align-items:center; gap:.3rem; }
.legend-line > span[hidden] { display:none; }
.legend-line .pill { flex:none; min-width:3.6rem; }
.stats { font-size:1rem; font-variant-numeric:tabular-nums; }
.stats td, .stats th { padding:.35rem .75rem; }
.stats .n { text-align:right; }
.stats td.why { white-space:nowrap; }
table + .legend { margin-top:.5rem; }
.tip { text-decoration:underline dotted; text-underline-offset:3px; cursor:help; }
"""

TRANSPORT = {"quic": "QUIC", "webtransport": "H3/WT"}
TP = {"quic": "Q", "webtransport": "W"}
INFERRED_TIP = ("Inferred draft: the client did not report the draft it negotiated, so the run is "
                "placed at the only draft both registrations list. Right unless a registration "
                "is out of date.")
RELAY_TIP = ("Runs against registered public relay endpoints. They also depend on the live "
             "deployment and the network path, so they inform but are not authoritative.")


def hover(text, title):
    return f'<span class="tip" title="{html.escape(title)}">{html.escape(text)}</span>'


def run_label(run):
    where = "docker" if run["source"] == "docker" else run["target"]
    return (f"{run['client']} → {run['relay']} {TRANSPORT.get(run['transport'], '')} "
            f"({where})").replace("  ", " ")


def pill(run):
    p, f, k = counts(run)
    if run["status"] == "skip":
        cls, text = "skip", "SKIP"
    elif p + f == 0:
        cls, text = "none", "0/0"
    else:
        cls = "pass" if f == 0 else "fail" if p == 0 else "partial"
        text = f"{p}/{p + f}"
    tip = [f"{run['client']} → {run['relay']} {run['mode']}", run["target"]]
    tip.append({"confined": f"confined run, pinned to draft-{run['draft']} ({run.get('confined')})",
                "reported": f"client reported draft-{run['draft']}",
                "inferred": f"inferred draft-{run['draft']}: the client reported no draft; "
                              "it is the only draft both registrations list",
                "unplaced": f"draft unknown: {run.get('reason', '')}"}[run["basis"]])
    if run["status"] == "skip":
        tip.append(run["skip_reason"])
    else:
        tip.append(f"passed {p}, failed {f}, skipped {k} (run status {run['status']})")
        tip += [f"✗ {t['id']}" + (f": {t['message']}" if t.get("message") else "")
                for t in run["tests"] if t["status"] == "fail"]
        tip += [f"− {t['id']}" + (f": {t['message']}" if t.get("message") else "")
                for t in run["tests"] if t["status"] == "skip"]
    tp = TP.get(run["transport"], "")
    body = (f'<span class="tp">{tp}</span>' if tp else "") + f'<span class="fr">{text}' \
        + ('<span class="b">P</span>' if run["basis"] == "confined" else "") + "</span>"
    src = " relay" if run["source"] == "remote" else ""
    attrs = f'class="pill {cls} {run["basis"]}{src}" title="{html.escape(chr(10).join(tip))}"'
    if run["log"]:
        result = f'<a {attrs} href="{html.escape(run["log"])}">{body}</a>'
    else:
        result = f'<span {attrs}>{body}</span>'
    return (f'<span class="run {run["basis"]}-run{" remote-run" if src else ""}" '
            f'data-draft="{run["draft"] or ""}" data-label="{html.escape(run_label(run))}">'
            f"{result}</span>")


def page(title, nav, body, script=""):
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
            f'<meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>{html.escape(title)}</title><style>{CSS}</style></head>'
            f'<body><div class="container">{nav}{body}</div>{script}</body></html>\n')


def navbar(drafts, current, root, per_draft=""):
    """Site nav; per-draft pages are one matrix chosen by a draft dropdown."""
    def link(key, label, href):
        cls = ' class="current"' if key == current else ""
        return f'<a href="{html.escape(href)}"{cls}>{html.escape(label)}</a>'
    here = current == "per-draft"
    opts = ("" if here else '<option value="-" selected hidden>Per draft</option>') \
        + '<option value="">Per draft: All drafts</option>' + "".join(
            f'<option value="{d}">Per draft: {d}</option>' for d in drafts)
    select = (f'<select class="draft-select{" current" if here else ""}" '
              f'data-href="{html.escape(per_draft)}index.html" aria-label="Per-draft view">'
              f"{opts}</select>")
    return ('<nav class="site">' + link("latest", "Latest", f"{root}index.html") + select
            + link("open-relays", "Public endpoints", f"{per_draft}open-relays.html")
            + link("history", "History", f"{root}history.html")
            + link("trends", "Trends", f"{root}trends.html") + "</nav>" + NAV_SCRIPT)


NAV_SCRIPT = """<script>
document.querySelectorAll("select.draft-select").forEach(sel => {
  sel.addEventListener("change", () => {
    if (window.PER_DRAFT) return window.PER_DRAFT(sel.value);
    location.href = sel.dataset.href + (sel.value ? "?draft=" + sel.value : "");
  });
});
</script>"""


def order_key(run):
    return (run["transport"], run["mode"], run["target"])


def legend():
    """One-line legend; details are in each pill's hover."""
    def pl(cls, tp, fr):
        return f'<span class="pill {cls}"><span class="tp">{tp}</span><span class="fr">{fr}</span></span>'
    items = [pl("pass", "Q", "7/7") + pl("partial", "W", "5/7") + pl("fail", "Q", "0/7")
             + " all / some / none passed; Q = raw QUIC, W = H3/WT",
             pl("pass", "Q", "7/7") + " docker",
             pl("pass relay", "Q", "7/7") + hover("public relay", RELAY_TIP),
             pl("pass inferred", "Q", "7/7") + hover("inferred draft", INFERRED_TIP),
             "hover a pill for details"]
    flag = ('<span class="lg-badge"><span class="badge">D22</span> draft tested</span>'
            '<span class="lg-badge"><span class="badge">D?</span> draft unknown</span>'
            '<span class="lg-mismatch"><span class="badge mismatch">D18≠22</span>'
            " runs at different drafts</span>")
    spans = [f"<span>{i}</span>" for i in items]
    return '<div class="legend-line">' + "".join(spans[:-1]) + flag + spans[-1] + "</div>"


def toggles(remote):
    out = ('<div class="toggles"><label><input type="checkbox" data-toggle="show-inferred"> '
           + hover("Show inferred", INFERRED_TIP) + "</label>")
    if remote:
        out += ('<label><input type="checkbox" data-toggle="show-remote"> '
                + hover("Show relay runs (public endpoints)", RELAY_TIP) + "</label>")
    return out + "</div>"


SCRIPT = """<script>
"use strict";
const PUBLIC_PAGE = %s, B = document.body.classList, Q = new URLSearchParams(location.search);
let draft = "";
if (PUBLIC_PAGE) B.add("show-remote");
const shown = el => !(el.matches(".inferred-run") && !B.contains("show-inferred")) &&
  !(el.matches(".remote-run") && !B.contains("show-remote"));
function refresh() {
  document.querySelectorAll("td.cell").forEach(td => {
    const by = {};
    let any = false;
    td.querySelectorAll(".run").forEach(el => {
      const on = shown(el);
      const d = el.dataset.draft || "?";
      if (on) (by[d] = by[d] || []).push(el.dataset.label);
      const vis = on && (!draft || el.dataset.draft === draft);
      el.classList.toggle("off-draft", !vis);
      any = any || vis;
    });
    td.querySelectorAll(".trow").forEach(r =>
      r.classList.toggle("off", !r.querySelector(".run:not(.off-draft)")));
    // The badge names the cell's draft where the view does not fix it.
    const ds = Object.keys(by).sort((a, b) => (a === "?") - (b === "?") || a - b);
    const b = td.querySelector(".badge");
    const flag = !draft && ds.length > 1;
    b.classList.toggle("mismatch", flag);
    b.textContent = !any || draft ? "" : ds.length ? "D" + ds.join("≠") : "";
    td.classList.toggle("badged", !!b.textContent);
    td.classList.toggle("tall", flag);
    b.title = flag ? ds.map(d => (d === "?" ? "draft unknown" : "draft-" + d) + ":\\n  " +
      by[d].join("\\n  ")).join("\\n") :
      b.textContent === "D?" ? "draft unknown: hover a pill for the reason" : "";
    td.dataset.shown = any ? 1 : 0;
  });
  const table = document.querySelector("table.matrix");
  if (!table) return;
  const rows = [...table.tBodies[0].rows], cols = table.tHead.rows[0].cells.length;
  rows.forEach(tr => tr.classList.toggle("hidden-line", ![...tr.cells].some(c => c.dataset.shown === "1")));
  for (let i = 1; i < cols; i++) {
    const on = rows.some(tr => tr.cells[i].dataset.shown === "1");
    [table.tHead.rows[0], ...rows].forEach(tr => tr.cells[i].classList.toggle("hidden-line", !on));
  }
  document.querySelectorAll(".lg-mismatch, .lg-badge").forEach(e => { e.hidden = !!draft; });
  const n = document.querySelectorAll("td.cell[data-shown='1']").length;
  document.querySelectorAll(".empty-note").forEach(p => {
    p.hidden = !(p.dataset.missing.split(" ").includes(draft) || !draft);
  });
  const h = document.getElementById("view-title");
  if (h && !PUBLIC_PAGE) document.title = h.textContent =
    "MoQT Interop " + (draft ? "at draft-" + draft : "by Draft");
  const c = document.getElementById("view-cells");
  if (c) c.textContent = n + " cells shown";
}
if (!PUBLIC_PAGE) {
  window.PER_DRAFT = d => {
    draft = d;
    if (d) Q.set("draft", d); else Q.delete("draft");
    history.replaceState(null, "", Q.toString() ? "?" + Q : location.pathname);
    refresh();
  };
  draft = Q.get("draft") || "";
  document.querySelectorAll("select.draft-select").forEach(sel => { sel.value = draft; });
}
// ?relay=1&inferred=1 override the stored toggles; inferred is on by default.
const URL_KEYS = {"show-remote": "relay", "show-inferred": "inferred"};
document.querySelectorAll("[data-toggle]").forEach(cb => {
  const k = cb.dataset.toggle, q = Q.get(URL_KEYS[k]);
  let stored = null;
  try { stored = localStorage.getItem("perdraft-" + k); } catch (e) {}
  cb.checked = stored === null ? k === "show-inferred" : stored === "1";
  if (q !== null) cb.checked = q === "1";
  B.toggle(k, cb.checked);
  cb.addEventListener("change", () => {
    B.toggle(k, cb.checked);
    try { localStorage.setItem("perdraft-" + k, cb.checked ? "1" : "0"); } catch (e) {}
    refresh();
  });
});
refresh();
</script>"""


def cell_rows(cell, docker_slot=True):
    """One grid row per transport: docker slot, relay slot."""
    order = {"quic": 0, "webtransport": 1, "": 2}
    rows = []
    for t in sorted({r["transport"] for r in cell}, key=lambda t: order.get(t, 3)):
        rs = sorted((r for r in cell if r["transport"] == t), key=order_key)
        dk = "".join(pill(r) for r in rs if r["source"] == "docker")
        rl = "".join(pill(r) for r in rs if r["source"] == "remote")
        rows.append('<div class="trow">'
                    + (f'<span class="slot docker">{dk}</span>' if docker_slot else "")
                    + f'<span class="slot relay">{rl}</span></div>')
    return "".join(rows)


def matrix(runs, docker_slot=True):
    clients = sorted({r["client"] for r in runs})
    relays = sorted({r["relay"] for r in runs})
    cells = {}
    for r in runs:
        cells.setdefault((r["client"], r["relay"]), []).append(r)
    head = "".join(f'<th class="relay">{html.escape(x)}</th>' for x in relays)
    rows = []
    for c in clients:
        tds = []
        for x in relays:
            cell = cells.get((c, x), [])
            tds.append('<td class="cell"><span class="badge"></span>'
                       f'<div class="pills">{cell_rows(cell, docker_slot) if cell else ""}</div></td>')
        rows.append(f'<tr><td class="client">{html.escape(c)}</td>{"".join(tds)}</tr>')
    return (f'<div class="scroll"><table class="matrix"><thead><tr><th>Client ↓ / Relay →</th>'
            f'{head}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>')


def render_open(model, drafts, root):
    runs = [r for r in model["runs"] if r["source"] == "remote"]
    body = ("<h1>MoQT Interop on Public Endpoints</h1>"
            f'<p class="meta">Nightly {html.escape(model["run"]["timestamp"])} · {len(runs)} runs '
            "against registered public relay endpoints, all drafts. Results also depend on the "
            "live deployment and the network path. Each cell names its draft; D? = "
            "the client reported none and the pair shares several drafts.</p>"
            + toggles(remote=False) + legend() + matrix(runs, docker_slot=False))
    return page("MoQT Public Endpoints", navbar(drafts, "open-relays", root), body,
                SCRIPT % "true")


def summary(model, drafts):
    """Cells per draft by basis and source, and unplaced runs by reason."""
    runs = model["runs"]

    def cells(rs, src, bases):
        return len({(r["client"], r["relay"]) for r in rs
                    if r["source"] in src and r["basis"] in bases})
    strict = ("confined", "reported")
    rows = []
    for d in drafts:
        rs = [r for r in runs if r["draft"] == d]
        rows.append(f'<tr><td><a href="?draft={d}">draft-{d}</a></td>'
                    f'<td class="n">{cells(rs, ["docker"], strict)}</td>'
                    f'<td class="n">{cells(rs, ["docker"], strict + ("inferred",))}</td>'
                    f'<td class="n">{cells(rs, ["docker", "remote"], strict + ("inferred",))}</td>'
                    + "".join(f'<td class="n">{sum(r["basis"] == b for r in rs)}</td>'
                              for b in ("reported", "inferred", "confined")) + "</tr>")
    other = {}
    for r in runs:
        if r["draft"] is not None and r["draft"] not in drafts:
            other[r["draft"]] = other.get(r["draft"], 0) + 1
    unplaced = [r for r in runs if r["draft"] is None and r["status"] != "skip"]
    reasons = {}
    for r in unplaced:
        reasons.setdefault(r["reason"], []).append(r)
    ul = "".join(
        f'<tr><td class="n">{len(v)}</td><td class="why">{html.escape(k)}</td><td>'
        + html.escape(", ".join(sorted({x['client'] for x in v}))) + "</td></tr>"
        for k, v in sorted(reasons.items(), key=lambda kv: -len(kv[1])))

    def th(text, title):
        return f'<th class="n">{hover(text, title)}</th>'

    head = (th("Reported cells", "Client × relay cells with a docker run whose client reported "
                                 "this draft, or a confined run.")
            + th("+ inferred", "Adds docker runs with an inferred draft (the default view). "
                 + INFERRED_TIP)
            + th("+ relay runs", "Adds runs against public relay endpoints, reported or inferred.")
            + th("Reported runs", "Runs whose client reported negotiating this draft.")
            + th("Inferred runs", INFERRED_TIP)
            + th("Confined runs", "Runs pinned to this draft: one side was held to it (ADR 004)."))
    return ("<h2>Coverage by draft</h2>"
            f'<table class="stats"><thead><tr><th>Draft</th>{head}'
            "</tr></thead><tbody>" + "".join(rows) + "</tbody></table>"
            + ('<p class="legend">Placed at drafts without a view (All drafts shows them): '
               + ", ".join(f"draft-{k}: {v}" for k, v in sorted(other.items())) + "</p>"
               if other else "")
            + f"<h2>Unplaced runs ({len(unplaced)})</h2>"
            '<p class="legend">By reason, with the clients involved. All drafts shows them '
            "with a D? badge; the single-draft views do not.</p>"
            '<table class="stats"><thead><tr><th class="n">Runs</th><th>Reason</th><th>Clients</th></tr>'
            f"</thead><tbody>{ul}</tbody></table>")


def render_matrix(model, drafts, root):
    runs = model["runs"]
    body = ('<h1 id="view-title">MoQT Interop by Draft</h1>'
            f'<p class="meta">Nightly {html.escape(model["run"]["timestamp"])} · '
            '<span id="view-cells"></span>. Pick a draft in the nav; All drafts shows every '
            "run with its cell's draft badge, D? where the draft is unknown (hover a pill for "
            "the reason). By default docker runs are shown, inferred drafts dashed.</p>"
            + toggles(remote=True) + legend() + matrix(runs)
            + ('<p class="meta empty-note" data-missing="'
               + " ".join(str(d) for d in drafts if not any(r["draft"] == d for r in runs))
               + '">No run in this nightly negotiated '
               + ", ".join(f"draft-{d}" for d in drafts
                           if not any(r["draft"] == d for r in runs))
               + ". Pairs that share it and a newer draft negotiate the newer one; confined "
               "runs fill it.</p>" if any(not any(r["draft"] == d for r in runs) for d in drafts)
               else "")
            + summary(model, drafts))
    return page("MoQT Interop by Draft", navbar(drafts, "per-draft", root), body,
                SCRIPT % "false")


def redirect(d):
    """draft-NN.html: forwards to the matrix filtered to draft NN."""
    url = f"index.html?draft={d}"
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8">'
            f'<meta http-equiv="refresh" content="0; url={url}"><title>draft-{d}</title></head>'
            f'<body><a href="{url}">draft-{d}</a></body></html>\n')


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("results_dir")
    ap.add_argument("--pinned", action="append", default=[], help="confined-run results dir")
    ap.add_argument("--out")
    ap.add_argument("--drafts", default="16,18,22")
    ap.add_argument("--config", default=os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                                     "..", "..", "implementations.json"))
    ap.add_argument("--log-base", help="URL prefix for log links (default: relative path)")
    ap.add_argument("--site-root", default="../", help="href prefix of the site root")
    a = ap.parse_args()
    out = a.out or os.path.join(a.results_dir, "per-draft")
    os.makedirs(out, exist_ok=True)
    drafts = [int(x) for x in a.drafts.split(",")]
    with open(a.config) as f:
        reg = json.load(f)["implementations"]
    model = build_model(a.results_dir, a.pinned, reg,
                        a.log_base or os.path.relpath(a.results_dir, out), out)
    with open(os.path.join(out, "data.json"), "w") as f:
        json.dump(model, f, indent=1)
    for d in drafts:
        with open(os.path.join(out, f"draft-{d}.html"), "w", encoding="utf-8") as f:
            f.write(redirect(d))
    with open(os.path.join(out, "index.html"), "w", encoding="utf-8") as f:
        f.write(render_matrix(model, drafts, a.site_root))
    with open(os.path.join(out, "open-relays.html"), "w", encoding="utf-8") as f:
        f.write(render_open(model, drafts, a.site_root))
    placed = sum(r["draft"] in drafts for r in model["runs"])
    print(f"per-draft: {len(model['runs'])} runs, {placed} placed at {drafts} -> {out}",
          file=sys.stderr)


if __name__ == "__main__":
    main()
