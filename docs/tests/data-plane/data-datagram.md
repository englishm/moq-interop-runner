# Datagram Delivery

| Attribute | Value |
|-----------|-------|
| Identifier | `data-datagram` |
| Status | Proposal |
| Specification revision | 1 |

## Purpose

This test verifies that a relay forwards objects its publisher sent as
datagrams, as datagrams, with their Object IDs, priority and payload intact.

## Protocol References

- [MoQT draft 18](https://datatracker.ietf.org/doc/html/draft-ietf-moq-transport-18): object datagrams and PUBLISH_DONE
- [MoQT Test](https://datatracker.ietf.org/doc/html/draft-afrind-moq-test): forwarding preference 3, datagrams
- [RFC 9221](https://www.rfc-editor.org/rfc/rfc9221) (QUIC datagrams), and HTTP Datagrams ([RFC 9297](https://www.rfc-editor.org/rfc/rfc9297)) over WebTransport

## Roles And Preconditions

As in [`data-subgroup-basic`](./data-subgroup-basic.md#roles-and-preconditions),
with routing prefix `("moq-test", "data-datagram", "<run-id>")`. Both
sessions must support datagrams on the transport under test.

## Canonical Case

```text
moq-test-00/3/0/0/2/4/5/64/32/20/1/1/0/-1/-1/0
```

Groups 0 through 2, objects 0 through 4 in each, every object in a datagram of
its own (object 0 is 64 bytes, the rest 32 bytes). The publisher waits 20
milliseconds between objects, rather than the shared default of 2, so that 15
datagrams do not arrive as one burst. It opens no streams.

## Procedure

As in [`data-subgroup-basic`](./data-subgroup-basic.md#procedure), generating
the canonical case above. The publisher sends PUBLISH_DONE once the datagrams
are sent, with TRACK_ENDED and Stream Count 0. Because datagrams can trail
PUBLISH_DONE, the subscriber keeps receiving for a short grace period after it
(the reference client uses 250 milliseconds) before judging.

## Success Criteria

- exactly 15 objects at groups 0 through 2 and object IDs 0 through 4, each
  received as a datagram, with effective Publisher Priority 128 and the
  expected payload;
- End of Group signaling follows the shared
  [baseline rule](./README.md#stimulus-and-verification): the publisher never
  sends it, a relay may add it, and the End of Group type on any datagram but
  a group's last (object 4) contradicts the delivered data and fails;
- downstream PUBLISH_DONE reports TRACK_ENDED.

## Failure And Timeout Behavior

As in `data-subgroup-basic`. A missing datagram fails the test.

## Open Questions

- Datagrams are unreliable. On a loss-free path, such as the Docker network,
  this revision treats a missing datagram as a relay failure. Over the public
  Internet a single loss can fail an otherwise correct relay; a future revision
  could allow a bounded loss there.

## Implementations

The moq-rs, aiomoqt and xquic test clients run `moq-test-datagram` with the same
tuple, each with its own choreography: moq-rs subscribes first and publishes
with PUBLISH, aiomoqt subscribes first with RENDEZVOUS_TIMEOUT, and xquic can
subscribe to a relay that generates the track itself. This identifier uses
the shared [publisher-first flow](./README.md#normal-publication-flow), so the
relay is tested on Namespace Prefix Matching and on the shared Stream Count
rule as well.

## Revision History

- Revision 1: Initial proposal.
