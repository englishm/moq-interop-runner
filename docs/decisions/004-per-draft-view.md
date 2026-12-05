# Decision: Per-Draft Results Pages

**Date:** 2026-12-02

**Status:** Proposed. Additional pages beside the nightly Interop Report; the
report's content and `run-interop-tests.sh` are unchanged, and
`generate-report.sh` changes only its layout (ADR 005).

## Problem

The report has one matrix: a cell per client × relay pair, aggregating every
endpoint, at whatever draft each run negotiated. Implementations now register
several drafts (18 and 22 are common), so a reader cannot ask "who
interoperates at draft-18?" from it. Each pair negotiates one draft per run,
normally the newest it shares, so drafts below a pair's newest common draft are
never exercised.

Data from the 2026-12-02 nightly (757 runs, 22 relay shards):

- 282 runs reported the negotiated version (TAP YAML `sessions.*.moqt_version`,
  `negotiated_version: draft-NN`, or moq-net's `negotiated: moq-transport-NN`);
  422 non-skipped runs reported nothing.
- Of reported runs, 43 (15%) differ from the runner's prediction; 39 of those
  are pairs sharing several drafts (26% of such pairs).
- No run negotiated draft-20: every pair sharing 20 also shares 22.

## Decision

`report/per-draft/generate.py` renders one client × relay matrix of runs
placed at the target drafts, default **16, 18 and 22**, from the same results
directory as the report (`summary.json` and the per-run TAP logs). A draft
dropdown selects All drafts or one draft; a single-draft view holds only runs
that ran at that draft. Draft 20 gets no view: every implementation that
registers 20 also registers 22, so pairs negotiate 22. Draft 23 gets no view.

### Placement

A run is placed at draft D when:

| Basis | Rule | Marking |
|---|---|---|
| reported | the client reported negotiating only D | plain |
| confined | a confined run pinned to D (see below) whose client reported D or nothing | `P` |
| inferred | the client reported nothing and D is the only draft both registrations list (a remote endpoint's `draft_version` replaces the relay's list) | dashed border |

Everything else is unplaced: runs that reported several drafts, negotiated
moq-lite, or reported nothing while the pair shares several drafts. Unplaced
runs are counted by reason below the matrix; All drafts shows them with a `D?`
badge, and no single-draft view does.

**Runs that report no version.** The prediction is not used to place a run:
for pairs sharing several drafts it is wrong for a quarter of the runs that can
be checked. When the pair shares exactly one draft the run cannot have
negotiated another unless a registration is stale; on 12-02 that inference
held for 126 of 130 checkable runs (the four misses: a stale relay
registration and a remote endpoint behind its `draft_version`). Inferred runs
are shown by default, with a dashed border; unticking "Show inferred" hides them. A confined run
whose client contradicts the pin is unplaced, not shown at the pin.

### Layout

- `index.html`: the matrix. The nav's Per draft dropdown picks the view:
  **All drafts** (default) or 16, 18, 22, also reachable as
  `index.html?draft=NN`; `draft-NN.html` redirects there. Rows and columns
  with nothing visible are hidden (sparse by design). By default the matrix
  shows docker runs only: controlled runs with known participants. All drafts
  also shows runs at drafts without a view and unplaced runs, whose badge reads
  `D?` (the pill's hover gives the reason). Below it: cells per draft by basis
  and source, and unplaced runs by reason.
  - "Show inferred" (on by default) shows inferred runs, with a dashed border.
  - "Show relay runs" adds runs against public relay endpoints, outlined. They
    depend on a live deployment and the network path, so they inform but are
    not authoritative.
  - `?relay=1&inferred=1` set the toggles from the URL, over the stored
    state, for links.
- Cell layout: at most one row per transport, the docker pill then the
  outlined relay pill. A pill is a rounded rectangle that fills its slot, one
  colour for the result: a bold black `Q` (raw QUIC) or `W` (H3/WT), then the
  count, right-aligned; the hover
  names the full transport. The slots are columns, so a relay pill keeps its
  place when docker has no result for that transport. For a docker relay
  with one endpoint the transport comes from the URL `make test` logged,
  else the URL it would pass (the registration's `docker.url`, or the
  Makefile default). `P` marks a confined run. Each pill links to its log;
  its hover lists the endpoint, placement basis, counts and failed and
  skipped tests.
- Pill semantics match the report: fraction = passed / (passed + failed),
  skips in the hover; a failed or timed-out run with no TAP results counts as
  one failed test; green all passed, yellow some failed, red none passed; grey
  for image-unavailable skips.
- Draft badge: a steel-blue chip, vertical along the right edge of the cell
  and its full height, reading `D22`: data about the test, kept apart from
  the result colours and the relay outline. It shows only where the view
  does not fix the draft (All drafts and Public endpoints; `D?` there for
  unplaced runs). In All drafts a cell whose visible runs ran at different
  drafts reads `D18≠22` with a red border, its hover listing the runs per
  draft, and the cell grows to fit it; that is likely a bug in a client,
  relay or the placement. On 12-02 the default view flags moxygen →
  aiomoqt-relay and moxygen → quic-zig (raw QUIC at one draft, H3/WT at the
  other). A single-draft view shows no badge.
- `open-relays.html`: public-endpoint runs only, all drafts, outlined and
  one row per transport as in the matrix, every cell badged with its draft
  (`D?` when unplaced).
- A one-line legend covers the essentials (colors, `Q`/`W`, docker vs outlined
  public relay, dashed inferred, the draft badge and mismatch flag); the detail is in each pill's
  hover. The toggles, the inferred and public relay legend items and the
  coverage headers explain themselves on hover (dotted underline).
  Toggles persist per viewer in `localStorage`.

The generator is Python 3 standard library only and renders the 757-run
nightly in under a second.

### Data sources

1. **Nightly runs, bucketed.** No extra tests. Coverage depends on version
   reporting; runs not reporting stay unplaced unless their pair shares one
   draft.
2. **Confined runs.** `run-interop-pinned.sh` runs docker client × relay pairs
   once per target draft both register, holding one side to that draft. It
   confines the client where the registration says how, so a pass shows the
   client held D while the relay offered its full set; it confines the relay
   only when the client cannot be. Runs record `pinned_draft` and `confined`
   (`client`, `relay`, `both`); a pair neither side can confine is not run.
   **Gap-fill** mode skips pairs the nightly already reported at D.

A role is confinable through a new optional `confine` block on its
registration role (schema addition, no effect on the nightly):

```json
"confine": {"env": {"MOQ_CLIENT_VERSION": "moq-transport-${MOQT_DRAFT_NUM}"}}
```

`env` and `args` are rendered with `${MOQT_DRAFT}` (`draft-NN`) and
`${MOQT_DRAFT_NUM}` (`NN`) into a compose override; `images` maps `draft-NN`
to a per-draft image; `drafts` limits which drafts it can be held to. A role
registered for a single draft is already confined.

Confinement known today from registrations, adapters and client sources
(each needs its maintainer's `confine` block):

| Implementation | Role | Mechanism | Drafts |
|---|---|---|---|
| moq-dev-rs, stitcher-moq, stitcher-moq-media, moq-net-media-ts | client | env `MOQ_CLIENT_VERSION=moq-transport-NN` | 18, 20, 22 |
| moqxr | client | env `MOQ_CLIENT_VERSION=draft-NN` | 22 |
| aiomoqt | client | env `DRAFT=NN` | 16, 18, 20, 22 |
| aiomoqt-relay | relay | env `DRAFT=NN` | 16, 18, 20, 22 |
| moqlivemock | client | env `DRAFT` | 18, 22 |
| quic-zig | client, relay | flag `--draft` | 17, 18, 22 |
| moq-go, moq-mbt, moqtopus, moq-playa, xquic-client, xquic-relay, moq-rs-draft-18 | both | single registered draft | one |
| moqx | relay | env `MOQX_MOQT_VERSIONS=[NN]` (a YAML list) | 16, 18, 22 |
| moxygen | relay | `moqrelayserver --versions NN` (CMD override through `args`) | 16, 18, 22 |
| imquic, moq-dev-js, moq5 | — | none registered | — |

`MOQ_CLIENT_VERSION` already passes through `docker-compose.test.yml`; the
others need the compose override.

## Publishing

### gh-pages placement

- `results/<ts>/per-draft/`: pages for that nightly, written once (the
  additive rule the report keeps for `results/<ts>/report.html`).
- `per-draft/`: a copy of the newest, overwritten each night, as the stable
  URL. Log links point at `results/<ts>/`.
- Navigation and the landing page are in ADR 005.

### Nightly hook

Two generator calls in `interop-report.yml`'s `publish` step, after
`generate-report.sh` (full step in ADR 005): one into
`results/<ts>/per-draft/`, one into `per-draft/` with `--log-base`. They run
no tests and need only the runner's `python3`. The `dry-run-report` job gets
the same step.

### Confined runs in CI

A separate workflow, `interop-per-draft.yml`, keeps confined runs out of the
nightly's critical path:

- Trigger: `workflow_run` on Interop Report completion (or a fixed later
  cron) and `workflow_dispatch`.
- Matrix: one job per docker relay registering a target draft (12 today),
  running `run-interop-pinned.sh --relay R --gap-fill <nightly summary>`.
- Publish: one job merges shard results into `results/<ts>/pinned/`,
  re-renders `results/<ts>/per-draft/` with `--pinned`, refreshes
  `per-draft/`, and pushes with fetch-rebase-retry, in the same concurrency
  group as the nightly publish so the two never race on gh-pages.

Cost, from 12-02 registrations: full confinement of the confinable multi-draft
clients is about 195 docker runs (draft-18: 77, draft-20: 20, draft-22: 98);
gap-fill is about 107 (62, 20, 25). At the nightly's observed ~15 s per docker
run that is 25–50 runner-minutes, about 5 minutes per relay shard plus image
pulls. Public endpoints are not confined in this phase: they cost the
endpoint operators traffic and add network variance; `make test-external`
already forwards `MOQ_CLIENT_VERSION` if that is wanted later.

## Coverage on 2026-12-02

Cells = client × relay pairs with at least one placed run.

| Draft | Possible (clients × relays registered) | Reported only | + inferred | + confined clients |
|---|---|---|---|---|
| 16 | 6 × 6 = 36 | 6 | 14 | — |
| 18 | 16 × 13 = 208 | 48 | 103 | ~171 |
| 20 | 7 × 4 = 28 | 0 | 0 | ~20 |
| 22 | 14 × 16 = 224 | 126 | 173 | ~196 |

The confined column counts client confinement only, assuming every client
mechanism in the table above is registered, and includes public relays
reached by confined clients. It leaves out the moqx and moxygen relay
mechanisms and stays an upper bound until runs confirm it; draft 16 is not
estimated. Draft-20 exists only through confined runs.

## Consequences

- No change to the report, the runner or registrations is required to
  publish the draft-16, 18 and 22 views; a draft-20 view needs confined runs.
- Version reporting is the lever for coverage: 113 runs are unplaced only
  because their client reports nothing while the pair shares several drafts
  (imquic, moq-dev-js, moq5, moqx, moxygen account for most).
