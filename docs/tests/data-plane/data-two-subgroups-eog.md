# Two Subgroups Per Group With End of Group Markers

| Attribute | Value |
|-----------|-------|
| Identifier | `data-two-subgroups-eog` |
| Status | Proposal |
| Specification revision | 1 |

## Purpose

This test verifies that a relay keeps two concurrent subgroups of one group
apart, and delivers the group's End of Group marker on the subgroup that
carried it.

## Protocol References

- [MoQT draft 18](https://datatracker.ietf.org/doc/html/draft-ietf-moq-transport-18): subgroups, Object Status, and PUBLISH_DONE
- [MoQT Test](https://datatracker.ietf.org/doc/html/draft-afrind-moq-test): forwarding preference 2, two subgroups per group; tuple field 12

## Roles And Preconditions

As in [`data-subgroup-basic`](./data-subgroup-basic.md#roles-and-preconditions),
with routing prefix `("moq-test", "data-two-subgroups-eog", "<run-id>")`.

## Canonical Case

```text
moq-test-00/2/0/0/2/6/6/64/32/2/1/1/1/-1/-1/0
```

Groups 0 through 2. Objects 0 through 5 of each group are data objects (object 0
is 64 bytes, the rest 32 bytes); even objects are on subgroup 0 and odd objects
on subgroup 1. Object 6 of each group is an End of Group status object, on
subgroup 0 by the same rule. The publisher opens 6 streams.

The canonical case starts at object 0, so it does not depend on whether
parity is taken of the Object ID or of its offset from the start object, which
MoQT Test leaves open.

## Procedure

As in [`data-subgroup-basic`](./data-subgroup-basic.md#procedure), generating
the canonical case above. Upstream PUBLISH_DONE reports TRACK_ENDED and Stream
Count 6.

## Success Criteria

The criteria of `data-subgroup-basic`, applied to this object set:

- exactly 18 data objects at groups 0 through 2 and object IDs 0 through 5,
  with effective Publisher Priority 128 and the expected payload;
- even objects on subgroup 0 and odd objects on subgroup 1;
- in every group, an End of Group status object at object 6 on subgroup 0, and
  no End of Group status at any other location;
- downstream PUBLISH_DONE reports TRACK_ENDED, and draining follows the shared
  [Stream Count rule](./README.md#stimulus-and-verification).

## Failure And Timeout Behavior

As in `data-subgroup-basic`.

## Open Questions

- As in [`data-subgroup-per-group-eog`](./data-subgroup-per-group-eog.md#open-questions),
  whether another representation of the marker is acceptable.

## Implementations

The moq-rs, aiomoqt and xquic test clients run `moq-test-two-subgroups-eog` with the same
tuple, each with its own choreography: moq-rs subscribes first and publishes
with PUBLISH, aiomoqt subscribes first with RENDEZVOUS_TIMEOUT, and xquic can
subscribe to a relay that generates the track itself. This identifier uses
the shared [publisher-first flow](./README.md#normal-publication-flow), so the
relay is tested on Namespace Prefix Matching and on the shared Stream Count
rule as well.

## Revision History

- Revision 1: Initial proposal.
