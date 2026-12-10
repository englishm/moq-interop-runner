# Datagram Delivery With End of Group Markers

| Attribute | Value |
|-----------|-------|
| Identifier | `data-datagram-eog` |
| Status | Proposal |
| Specification revision | 1 |

## Purpose

This test verifies that a relay forwards an End of Group status datagram at the
end of every group. It is [`data-datagram`](./data-datagram.md) with End of
Group markers enabled.

## Protocol References

- [MoQT draft 18](https://datatracker.ietf.org/doc/html/draft-ietf-moq-transport-18): object datagrams, Object Status, and PUBLISH_DONE
- [MoQT Test](https://datatracker.ietf.org/doc/html/draft-afrind-moq-test): forwarding preference 3; tuple field 12

## Roles And Preconditions

As in [`data-datagram`](./data-datagram.md#roles-and-preconditions), with
routing prefix `("moq-test", "data-datagram-eog", "<run-id>")`.

## Canonical Case

```text
moq-test-00/3/0/0/2/5/5/64/32/20/1/1/1/-1/-1/0
```

Groups 0 through 2. Objects 0 through 4 of each group are data datagrams
(object 0 is 64 bytes, the rest 32 bytes); object 5 is an End of Group status
datagram. The publisher waits 20 milliseconds between objects and opens no
streams.

## Procedure

As in [`data-datagram`](./data-datagram.md#procedure), generating the canonical
case above.

## Success Criteria

The criteria of `data-datagram`, applied to this object set:

- exactly 15 data datagrams at groups 0 through 2 and object IDs 0 through 4;
- in every group, an End of Group status datagram at object 5, and no End of
  Group status at any other location;
- no data datagram carries the End of Group type: the status datagram follows
  object 4, so the type on it would contradict the marker;
- downstream PUBLISH_DONE reports TRACK_ENDED.

## Failure And Timeout Behavior

As in `data-datagram`.

## Open Questions

- The open questions of [`data-datagram`](./data-datagram.md#open-questions).
- Whether a relay may fold the status datagram into the End of Group type of
  the group's last data datagram. This revision requires the status datagram.

## Implementations

The moq-rs, aiomoqt and xquic test clients run `moq-test-datagram-eog` with the same
tuple, each with its own choreography: moq-rs subscribes first and publishes
with PUBLISH, aiomoqt subscribes first with RENDEZVOUS_TIMEOUT, and xquic can
subscribe to a relay that generates the track itself. This identifier uses
the shared [publisher-first flow](./README.md#normal-publication-flow), so the
relay is tested on Namespace Prefix Matching and on the shared Stream Count
rule as well.

## Revision History

- Revision 1: Initial proposal.
