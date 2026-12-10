# One Subgroup Per Object

| Attribute | Value |
|-----------|-------|
| Identifier | `data-subgroup-per-object` |
| Status | Proposal |
| Specification revision | 1 |

## Purpose

This test verifies that a relay keeps each object on the subgroup its
publisher chose when every object travels on a subgroup stream of its own, and
that it neither merges those subgroups nor loses short streams.

## Protocol References

- [MoQT draft 18](https://datatracker.ietf.org/doc/html/draft-ietf-moq-transport-18): subgroups, subgroup streams, and PUBLISH_DONE
- [MoQT Test](https://datatracker.ietf.org/doc/html/draft-afrind-moq-test): forwarding preference 1, one subgroup per object

## Roles And Preconditions

As in [`data-subgroup-basic`](./data-subgroup-basic.md#roles-and-preconditions),
with routing prefix `("moq-test", "data-subgroup-per-object", "<run-id>")`.

## Canonical Case

```text
moq-test-00/1/0/0/1/3/4/64/32/2/1/1/0/-1/-1/0
```

Groups 0 and 1, objects 0 through 3 in each. Each object is the only object on
a subgroup whose ID equals its Object ID. Object 0 is 64 bytes, objects 1
through 3 are 32 bytes. The publisher opens 8 streams.

## Procedure

As in [`data-subgroup-basic`](./data-subgroup-basic.md#procedure), generating
the canonical case above. Upstream PUBLISH_DONE reports TRACK_ENDED and Stream
Count 8.

## Success Criteria

The criteria of `data-subgroup-basic`, applied to this object set:

- exactly 8 data objects at groups 0 and 1 and object IDs 0 through 3, with
  effective Publisher Priority 128 and the expected payload;
- every object on the subgroup whose ID equals its Object ID;
- downstream PUBLISH_DONE reports TRACK_ENDED, and draining follows the shared
  [Stream Count rule](./README.md#stimulus-and-verification).

## Failure And Timeout Behavior

As in `data-subgroup-basic`.

## Implementations

The moq-rs, aiomoqt and xquic test clients run `moq-test-subgroup-per-object` with the same
tuple, each with its own choreography: moq-rs subscribes first and publishes
with PUBLISH, aiomoqt subscribes first with RENDEZVOUS_TIMEOUT, and xquic can
subscribe to a relay that generates the track itself. This identifier uses
the shared [publisher-first flow](./README.md#normal-publication-flow), so the
relay is tested on Namespace Prefix Matching and on the shared Stream Count
rule as well.

## Revision History

- Revision 1: Initial proposal.
