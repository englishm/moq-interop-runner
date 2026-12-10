# Subscription With Forward State 0

| Attribute | Value |
|-----------|-------|
| Identifier | `data-forward-zero` |
| Status | Proposal |
| Specification revision | 1 |

## Purpose

This test verifies that a relay accepts a subscription with Forward State 0
and forwards no objects on it, while still ending it with PUBLISH_DONE when the
track ends.

## Protocol References

- [MoQT draft 18](https://datatracker.ietf.org/doc/html/draft-ietf-moq-transport-18): the FORWARD parameter, SUBSCRIBE_OK, and PUBLISH_DONE
- [MoQT Test](https://datatracker.ietf.org/doc/html/draft-afrind-moq-test): the tuple that describes the publisher's track

## Roles And Preconditions

As in [`data-subgroup-basic`](./data-subgroup-basic.md#roles-and-preconditions),
with routing prefix `("moq-test", "data-forward-zero", "<run-id>")`.

## Canonical Case

```text
moq-test-00/0/0/0/1/2/3/64/32/2/1/1/0/-1/-1/0
```

Groups 0 and 1, objects 0 through 2 in each, on subgroup 0. The publisher
sends whatever its upstream subscription asks for.

## Stimulus

The downstream SUBSCRIBE follows the
[common subscription stimulus](./README.md#common-subscription-stimulus) except
that it includes FORWARD with value 0.

## Procedure

1. Complete publisher SETUP and send PUBLISH_NAMESPACE for the routing prefix,
   then wait for REQUEST_OK.
2. Complete subscriber SETUP and send SUBSCRIBE for the 19-field Track
   Namespace and Track Name `track`, with FORWARD 0.
3. Accept the matching upstream SUBSCRIBE at the publisher. The relay may ask
   for Forward State 0 or 1 upstream; the publisher sends objects only in the
   latter case.
4. Once the downstream subscription is established, the publisher ends the
   track: it sends any objects its upstream subscription asks for, then
   PUBLISH_DONE with TRACK_ENDED and the number of streams it opened.
5. The subscriber waits for downstream PUBLISH_DONE, then a short grace period
   (the reference client uses 250 milliseconds), and judges.

## Success Criteria

The test passes when:

- the upstream SUBSCRIBE reaches the publisher with the full 19-field Track
  Namespace;
- the downstream subscriber receives SUBSCRIBE_OK;
- the subscriber receives no objects, on streams or as datagrams, before or
  after PUBLISH_DONE;
- downstream PUBLISH_DONE reports TRACK_ENDED with Stream Count 0 or the
  unknown-count sentinel.

## Failure And Timeout Behavior

A REQUEST_ERROR for the SUBSCRIBE fails the test, as does any object delivered
downstream.

## Implementations

The moq-rs, aiomoqt and xquic test clients run `moq-test-forward-zero` with the same
tuple, each with its own choreography: moq-rs subscribes first and publishes
with PUBLISH, aiomoqt subscribes first with RENDEZVOUS_TIMEOUT, and xquic can
subscribe to a relay that generates the track itself. This identifier uses
the shared [publisher-first flow](./README.md#normal-publication-flow), so the
relay is tested on Namespace Prefix Matching and on the shared Stream Count
rule as well.

## Revision History

- Revision 1: Initial proposal.
