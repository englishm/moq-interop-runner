# Non-Contiguous Group And Object IDs

| Attribute | Value |
|-----------|-------|
| Identifier | `data-increments` |
| Status | Proposal |
| Specification revision | 1 |

## Purpose

This test verifies that a relay forwards a track whose Group IDs and Object IDs
start above zero and skip values, without renumbering them, filling the gaps,
or treating a gap as the end of a group.

## Protocol References

- [MoQT draft 18](https://datatracker.ietf.org/doc/html/draft-ietf-moq-transport-18): Group and Object IDs, subgroup streams, and PUBLISH_DONE
- [MoQT Test](https://datatracker.ietf.org/doc/html/draft-afrind-moq-test): tuple fields 2, 3, 10 and 11

## Roles And Preconditions

As in [`data-subgroup-basic`](./data-subgroup-basic.md#roles-and-preconditions),
with routing prefix `("moq-test", "data-increments", "<run-id>")`.

## Canonical Case

```text
moq-test-00/0/10/3/24/7/3/40/24/2/7/2/0/-1/-1/0
```

Groups 10, 17 and 24, each with objects 3, 5 and 7 on subgroup 0. Object 3,
the first object of each group, is 40 bytes; objects 5 and 7 are 24 bytes. The
publisher opens 3 streams.

## Procedure

As in [`data-subgroup-basic`](./data-subgroup-basic.md#procedure), generating
the canonical case above. Upstream PUBLISH_DONE reports TRACK_ENDED and Stream
Count 3.

## Success Criteria

The criteria of `data-subgroup-basic`, applied to this object set:

- exactly 9 data objects, at groups 10, 17 and 24 and object IDs 3, 5 and 7,
  each on subgroup 0 with effective Publisher Priority 128 and the expected
  payload;
- no object at any other Group ID or Object ID;
- downstream PUBLISH_DONE reports TRACK_ENDED, and draining follows the shared
  [Stream Count rule](./README.md#stimulus-and-verification).

## Failure And Timeout Behavior

As in `data-subgroup-basic`.

## Implementations

The moq-rs, aiomoqt and xquic test clients run `moq-test-increments` with the same
tuple, each with its own choreography: moq-rs subscribes first and publishes
with PUBLISH, aiomoqt subscribes first with RENDEZVOUS_TIMEOUT, and xquic can
subscribe to a relay that generates the track itself. This identifier uses
the shared [publisher-first flow](./README.md#normal-publication-flow), so the
relay is tested on Namespace Prefix Matching and on the shared Stream Count
rule as well.

## Revision History

- Revision 1: Initial proposal.
