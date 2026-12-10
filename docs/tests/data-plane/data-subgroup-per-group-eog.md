# Subgroup Delivery With End of Group Markers

| Attribute | Value |
|-----------|-------|
| Identifier | `data-subgroup-per-group-eog` |
| Status | Proposal |
| Specification revision | 1 |

## Purpose

This test verifies that a relay delivers an End of Group status object at the
end of every group, on the same subgroup stream as the group's data, without
turning it into a data object or dropping it. It is
[`data-subgroup-basic`](./data-subgroup-basic.md) with End of Group markers
enabled.

## Protocol References

- [MoQT draft 18](https://datatracker.ietf.org/doc/html/draft-ietf-moq-transport-18): Object Status, subgroup streams, and PUBLISH_DONE
- [MoQT Test](https://datatracker.ietf.org/doc/html/draft-afrind-moq-test): tuple field 12, End of Group markers

## Roles And Preconditions

As in [`data-subgroup-basic`](./data-subgroup-basic.md#roles-and-preconditions),
with routing prefix `("moq-test", "data-subgroup-per-group-eog", "<run-id>")`.

## Canonical Case

```text
moq-test-00/0/0/0/2/5/5/64/32/2/1/1/1/-1/-1/0
```

Groups 0 through 2, each on subgroup 0. Objects 0 through 4 of each group are
data objects (object 0 is 64 bytes, objects 1 through 4 are 32 bytes). Object 5
of each group, the last slot, is an End of Group status object with no payload.
The publisher opens 3 streams.

## Procedure

As in [`data-subgroup-basic`](./data-subgroup-basic.md#procedure), generating
the canonical case above. Upstream PUBLISH_DONE reports TRACK_ENDED and Stream
Count 3.

## Success Criteria

The criteria of `data-subgroup-basic`, applied to this object set:

- exactly 15 data objects at groups 0 through 2 and object IDs 0 through 4,
  each on subgroup 0 with effective Publisher Priority 128 and the expected
  payload;
- in every group, an End of Group status object at object 5 on subgroup 0;
- no data object at object 5 of any group, and no End of Group status at any
  other location;
- downstream PUBLISH_DONE reports TRACK_ENDED, and draining follows the shared
  [Stream Count rule](./README.md#stimulus-and-verification).

## Failure And Timeout Behavior

As in `data-subgroup-basic`.

## Open Questions

- Whether a relay may represent the marker differently, for example by ending
  the subgroup with the End of Group stream type instead of a status object.
  This revision requires the status object the publisher sent.

## Implementations

The moq-rs, aiomoqt and xquic test clients run `moq-test-subgroup-per-group-eog` with the same
tuple, each with its own choreography: moq-rs subscribes first and publishes
with PUBLISH, aiomoqt subscribes first with RENDEZVOUS_TIMEOUT, and xquic can
subscribe to a relay that generates the track itself. This identifier uses
the shared [publisher-first flow](./README.md#normal-publication-flow), so the
relay is tested on Namespace Prefix Matching and on the shared Stream Count
rule as well.

## Revision History

- Revision 1: Initial proposal.
