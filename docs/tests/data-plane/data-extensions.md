# Object Extensions

| Attribute | Value |
|-----------|-------|
| Identifier | `data-extensions` |
| Status | Proposal |
| Specification revision | 1 |

## Purpose

This test verifies that a relay forwards the extensions (properties) a
publisher attaches to each object, both an even-typed integer one and an
odd-typed byte-string one, without dropping them.

## Protocol References

- [MoQT draft 18](https://datatracker.ietf.org/doc/html/draft-ietf-moq-transport-18): Object Extension Headers, subgroup streams, and PUBLISH_DONE
- [MoQT Test](https://datatracker.ietf.org/doc/html/draft-afrind-moq-test): tuple fields 13 and 14, the test integer and variable extensions

## Roles And Preconditions

As in [`data-subgroup-basic`](./data-subgroup-basic.md#roles-and-preconditions),
with routing prefix `("moq-test", "data-extensions", "<run-id>")`.

## Canonical Case

```text
moq-test-00/0/0/0/2/5/5/64/32/2/1/1/1/1/2/0
```

The object set of
[`data-subgroup-per-group-eog`](./data-subgroup-per-group-eog.md#canonical-case):
groups 0 through 2 on subgroup 0, data objects 0 through 4, and an End of Group
status object at object 5. Every data object also carries:

- an integer extension of type 2 (field 13 is 1; MoQT Test gives it type
  2 × 1), with a value the publisher chooses; and
- a byte-string extension of type 5 (field 14 is 2; type 2 × 2 + 1), with a
  value the publisher chooses.

The End of Group status objects carry no extensions.

## Procedure

As in [`data-subgroup-basic`](./data-subgroup-basic.md#procedure), generating
the canonical case above. Upstream PUBLISH_DONE reports TRACK_ENDED and Stream
Count 3.

## Success Criteria

The criteria of `data-subgroup-per-group-eog`, and:

- every data object carries an extension of type 2 and one of type 5.

Extension values are not compared: MoQT Test lets the publisher choose them.

## Failure And Timeout Behavior

As in `data-subgroup-basic`.

## Open Questions

- Whether an extension the relay adds (one the publisher did not send) fails
  the test. MoQT allows extensions to be added as objects cross the network
  (draft 22, Sections 7.1 and 11.2), but forbids a relay to add one it
  supports unless that extension's rules allow it (Section 8.4). This revision
  checks only that the publisher's two arrive. The moq-rs client also requires
  exactly two.

## Implementations

The moq-rs, aiomoqt and xquic test clients run `moq-test-extensions` with the same
tuple, each with its own choreography: moq-rs subscribes first and publishes
with PUBLISH, aiomoqt subscribes first with RENDEZVOUS_TIMEOUT, and xquic can
subscribe to a relay that generates the track itself. This identifier uses
the shared [publisher-first flow](./README.md#normal-publication-flow), so the
relay is tested on Namespace Prefix Matching and on the shared Stream Count
rule as well.

## Revision History

- Revision 1: Initial proposal.
