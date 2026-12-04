# Decision: Report Site Structure, History and Trends

**Date:** 2026-12-02

**Status:** Proposed. Builds on [004](004-per-draft-view.md). Published run
reports stay as written.

## Problem

The site's root `index.html` lists every published run: 312 since 2026-02-08,
regenerated each night by scanning every `summary.json`. Readers want the
latest results, which sit one click away in `results/<ts>/report.html`. Nothing
shows how interop changes over time.

What gh-pages holds (2026-12-02): `results/<ts>/` for 312 runs, each with
`summary.json`, `report.html`, every TAP log and `mlog/`. 86,171 logs, 879 MB
raw (about 80 MB packed); summaries 25 MB. Every run since the first has the
same summary shape (`runs`, `target_version`, `timestamp`), so stats can be
backfilled from the published logs.

## Decision

### Site layout

| Path | Content | Written |
|---|---|---|
| `index.html` | latest run's report with the site nav | each night |
| `per-draft/` | matrix with draft dropdown, `draft-NN.html` redirects, public endpoints (004) | each night |
| `history.html` | one row per run: target, runs, passed, failed, pass rate, implementations, cells | each night |
| `trends.html`, `trends.json` | trends page and its data | each night |
| `results/<ts>/` | `report.html`, `summary.json`, logs, `stats.json`, `per-draft/` | once |

Every generated page carries one nav: Latest · Per draft (one dropdown: All
drafts, 16, 18, 22) · Public endpoints · History · Trends.

`index.html` is a copy of `results/<ts>/report.html` with a
`<base href="results/<ts>/">`, so the report's relative links resolve into its
run directory unchanged, and the nav inserted at the top of its container so
it aligns with the content. Every page is left-justified: the report's
container loses its centred 1200px cap (`.container { max-width: none; }`,
one line in each of `generate-report.sh`'s style blocks), so the content
starts at the left padding like the nav and a wide matrix extends to the
right instead of pushing the page off centre. Its matrix cells no longer wrap
(`.matrix td { white-space: nowrap; }`), so a version tag stays beside its
pill. The per-draft, history and trends pages use the same layout. Its "All Runs"
link points at `history.html`. Older reports are not rewritten: their back
link already resolves to the site root, which now shows the latest run and the
nav.

### Publish step

After `generate-report.sh` writes the new run's `report.html`, the publish step
runs, in place of `mv results/index.html index.html` and its href rewrite:

```sh
B=main/report/site/build.py
python3 $B stats "results/$TIMESTAMP"
python3 main/report/per-draft/generate.py "results/$TIMESTAMP" \
  --out "results/$TIMESTAMP/per-draft" --site-root ../../../
python3 main/report/per-draft/generate.py "results/$TIMESTAMP" \
  --out per-draft --log-base "../results/$TIMESTAMP" --site-root ../
python3 $B trends .
python3 $B pages . --latest "$TIMESTAMP" || mv results/index.html index.html
rm -f results/index.html
```

If `pages` fails, the old run list becomes the index, as today. Only
`results/<ts>/` is new; `index.html`, `history.html`, `trends.*` and
`per-draft/` are overwritten. The `dry-run-report` job runs the same lines and
extends its additive check: no file under an older `results/<ts>/` changes.

Besides those CSS lines, `generate-report.sh` needs no change. Optional
changes, for the maintainer:

- stop writing `results/index.html` (its all-runs scan is the script's
  slowest part and the list is no longer used);
- label the report's back link "History", pointing at `../../history.html`;
- match the per-draft pages' labels (004): a `D22` draft chip, with
  `D18≠22` and a red border for a cell whose endpoints negotiated different
  drafts in place of `18/22`; the transport inside the pill as a bold `Q` or
  `W`; public-endpoint pills outlined as on the per-draft pages.

### PR previews

`report-preview.yml` renders a pull request's site from its code and the
newest published runs when a maintainer applies the `preview` label, with
read-only permissions. `report-preview-publish.yml`, triggered by its
completion, copies the rendered files to `previews/pr-<N>/` on gh-pages
without running PR code, and removes them when the PR closes.

### Trends data

`results/<ts>/stats.json`, written once per run by `build.py stats`:

```json
{"v": 1, "id": "<ts>", "timestamp": "...", "target": "draft-18",
 "tests": ["setup-only", "..."],
 "rows": [["client", "relay", "mode", 22, "reported", "pass", 7, 0, 1, [0, 1], []]]}
```

One row per run: client, relay, mode, placed draft (004; null if unplaced),
basis, status, passed, failed, skipped (a failed run with no TAP output counts
one failure), and the indexes of passed and failed tests.

`trends.json` concatenates every `stats.json` with implementations, modes and
test ids dictionary-encoded. `build.py trends` rebuilds it each night from the
`stats.json` files of the six months before the newest run (0.7 s for 312
runs), so a corrected run's stats take effect without migration.

| Measure (312 runs, 90,495 rows) | Value |
|---|---|
| `stats.json`, 757-run nightly | 77 KB |
| all `stats.json` | 8.4 MB |
| `trends.json` | 3.7 MB raw, 146 KB gzip |
| growth per night | ~40 KB raw (~15 MB a year, ~0.6 MB gzip) |

Budget: `trends.json` under 1 MB gzip and its rebuild under 5 s. The window
holds it there: 185 runs, 3.3 MB raw, 142 KB gzip.

**Backfill.** One `workflow_dispatch` job: blobless-fetch gh-pages, run
`build.py backfill . --git-dir . --runner-repo main`, which reads each run's
summary and logs through `git cat-file --batch` and places runs with
`implementations.json` as of that run (from `main` history), then commit the
312 `stats.json` files and `trends.json`. Locally: fetching all log blobs took
about 2 minutes and the backfill 23 s.

### Trends page

Five small charts, one point per nightly run: tests passed, pass rate, tests
run (passed + failed), implementations, client × relay cells. Filters:
implementation as client, relay or either, listing those `implementations.json`
registers (an entry renamed since starts at its rename); draft (16, 18, 22, unplaced);
inferred runs on or off (off by default, as in the matrix); transport (raw QUIC, WebTransport, unspecified);
docker or public endpoint; test case. Filters persist in `localStorage` and
can be set by query string (`trends.html?impl=…&draft=22`) for links. Hovering
shows a run's values; clicking opens its report.

Static, no build step: vanilla JavaScript drawing inline SVG. The page needs
line charts of a few hundred points and a filter loop over ~100k rows, which
takes milliseconds; a charting library would add a pinned third-party
dependency and about 200 KB for features the page does not use. Styling
shares the report's colors.

## Consequences

- The root page answers "what passes now"; history and trends move off it.
- Trends depend on draft placement (004), so they share its limits: runs that
  report no version are inferred or unplaced.
- gh-pages grows by one `stats.json` and a rewritten `trends.json` each night;
  git deltas absorb most of the rewrite.
