# MoQ Interop Runner

A framework for testing interoperability between MoQT (Media over QUIC Transport) implementations.

## Why Interoperability Testing?

The IETF standards process requires "multiple, independent, and interoperable implementations" before a specification can advance ([RFC 2026](https://datatracker.ietf.org/doc/html/rfc2026)). Interop testing catches ambiguities in specs that only surface when different teams interpret the same text differently, and builds confidence that implementations will work together in real deployments.

This project is modeled on the [QUIC Interop Runner](https://github.com/quic-interop/quic-interop-runner), which was instrumental during QUIC standardization.

## Non-Goals

**Reference compliance testing.** This project tests whether different MoQT implementations can successfully communicate with each other - interoperability, not compliance. We're not building a reference implementation that serves as the definitive arbiter of spec compliance. Interop testing happens *between* implementations - if two implementations agree and work together, that's what we care about.

**Adversarial/negative testing.** Our test cases follow scenarios that occur between valid MoQT implementations. We don't require test clients to produce malformed messages or violate the protocol to test error handling. That kind of negative testing requires purpose-built tools capable of representing illegal protocol states - not something we expect from production MoQT implementations.

**Browser-based implementations (for now).** The current Docker-based flow assumes CLI execution. Non-browser TypeScript/Bun clients work via WebTransport polyfills (e.g. moq-dev-js), but browser-only implementations can't plug in directly today.

## Getting Started

Start with **[Getting Started](docs/GETTING-STARTED.md)** for a guided walkthrough; run `make help` to discover commands.

## Prerequisites

- **Docker** with buildx support (for building multi-platform images)
- **jq** (for parsing JSON configuration)
- **openssl** (for generating TLS certificates)
- **bash** (works with macOS default bash 3.2+)

## Overview

This project provides:

- **Implementation Registry** (`implementations.json`) - A catalog of MoQT implementations with their capabilities, Docker images, and public relay endpoints
- **Test Orchestration** - Scripts to run interop tests across implementation combinations
- **Test Specifications** (`docs/TEST-SPECIFICATIONS.md`) - Standardized test cases that any implementation can implement

## Quick Start

```bash
# List registered implementations and their endpoints
make interop-list

# Build the moq-rs test client (one-time, takes a few minutes)
make build-moq-rs BUILD_ARGS="--target client"

# Run tests against all public relays
make interop-remote
```

Filter a single relay: `make interop-remote RELAY=moxygen`. See [Getting Started](docs/GETTING-STARTED.md) for more, or `make help` for all commands.

## Registered Implementations

| Implementation | Organization | Draft Versions | Roles | Public Endpoints |
|----------------|--------------|----------------|-------|------------------|
| moq-rs | Cloudflare | 14 | relay, client | `https://draft-14.cloudflare.mediaoverquic.com:443/moq` |
| moq-rs (draft-16) | Cloudflare | 16 | relay, client | |
| moq-ng (experimental) | Cloudflare | 18, 22 | relay | `moqt://moq-ng.cloudflare.mediaoverquic.com:443` |
| moxygen | Meta | 16, 18 | relay, client | `https://fb.mvfst.net:9448/moq-relay` |
| moq (moq-dev) | Luke Curley | 18, 20, 22 | relay, client | `https://cdn.moq.dev/anon` |
| moq (moq-dev, JS) | Luke Curley | 18, 20, 22 | client | |
| quiche-moq | Google | 16 | relay | `https://quichemoq.dev:443` |
| moqtransport | TUM | 13 | relay | (no persistent relay) |
| MOQtail | OzU | 18-22 | relay | `https://relay.moqtail.dev`, `https://relay.moqtail.dev:8244`  |
| libquicr | Cisco | 14 | relay | `https://us-west-2.relay.quicr.org:33437/relay` |
| imquic | Meetecho | 16-18 | relay, client | `https://lminiero.it:9000` |
| moq-go | Vsevolod Strukchinsky | 22 | relay, client |  |
| moqtopus | Kota Yatagai | 18 | client |  |
| xquic-client | Alibaba | 22 | client |  |
| xquic-relay | Alibaba | 22 | relay | `https://moq.xquic.org:443/moqt` |
| xRelay | Ant Group | 22 | relay | |
| moq-web (Typescript) | Cisco | 18-22 | client | |
| qdroid (Kotlin,C++) | Cisco | 18 | client | |
| quicr-mac (Swift,C++) | Cisco | 18 | client | |
| laps (C++) | Cisco | 18 | Relay | `https://relay.quicr.org:33437/relay` |
| moqlivemock | Eyevinn | 18, 22 | relay, client, publisher | `https://moqlivemock.demo.osaas.io:443/moq`, `moqt://moqlivemock.demo.osaas.io:443` (publisher) |
| stitcher-moq | Paramount | 18-22 | relay, client | `https://34-72-6-160.sslip.io:443`, `moqt://34-72-6-160.sslip.io:443` |
| stitcher-moq-media | Paramount | 18-22 | client (media area: `cmsf-live-join`, `cmsf-late-join-idle-catalog`) | |
| moq-net-media-ts | t0ms | 18-22 | client (media area: `ts-carriage-integrity`, `ts-late-subscriber`) | |




This table is a snapshot — run `make interop-list` or see [`implementations.json`](./implementations.json) for the current state. See [IMPLEMENTATIONS.md](./IMPLEMENTATIONS.md) for how to add your implementation.

## Test Cases

Tests are organized by functional category:

| Test | Category | Description |
|------|----------|-------------|
| `setup-only` | Session | Connect, complete SETUP exchange, close gracefully |
| `announce-only` | Namespace | Announce namespace, receive OK, close |
| `publish-namespace-done` | Namespace | Announce, then send PUBLISH_NAMESPACE_DONE |
| `subscribe-namespace-lifecycle` | Namespace | Observe namespace publication and withdrawal from a subscriber |
| `publish-namespace-multi-publisher-retention` | Namespace | Retain a shared namespace after one publisher withdraws |
| `subscribe-error` | Subscription | Subscribe to non-existent track, expect error |
| `rendezvous-timeout` | Subscription | Subscribe with a rendezvous window, expect TIMEOUT |
| `announce-subscribe` | Subscription | Publisher announces, subscriber subscribes |
| `subscribe-before-announce` | Subscription | Subscribe before publisher announces |

See the [test catalog](./docs/tests/README.md) for organization and contribution
guidance, and [docs/tests/TEST-CASES.md](./docs/tests/TEST-CASES.md) for the
existing detailed specifications with protocol references.

## Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                      Test Orchestrator                          │
│  (run-interop-tests.sh / Makefile)                              │
│  - Reads implementations.json                                    │
│  - Manages Docker containers or tests remote endpoints           │
│  - Collects results                                              │
└─────────────────────────────────────────────────────────────────┘
         │                                    │
         ▼                                    ▼
┌─────────────────────┐            ┌─────────────────────┐
│   Test Client       │            │   Relay Under Test  │
│   (Docker image)    │───────────▶│   (Docker or remote)│
│                     │   MoQT     │                     │
│   Runs test cases,  │            │   Implementation    │
│   reports results   │            │   being tested      │
└─────────────────────┘            └─────────────────────┘
```

## Key Files

| Path | Purpose |
|------|---------|
| `implementations.json` | Implementation registry (the central config file) |
| `run-interop-tests.sh` | Main test orchestration script |
| `Makefile` | All commands — run `make help` to see them |
| `docs/` | [Getting started](docs/GETTING-STARTED.md), test specs, interface docs |
| `adapters/` | Thin Docker wrappers for implementations ([README](adapters/README.md)) |
| `builds/` | Source-based Docker builds ([README](builds/README.md)) |

## Related Projects

### MoQT Implementations

- [moq-rs](https://github.com/cloudflare/moq-rs) - Cloudflare (Rust)
- [moxygen](https://github.com/facebookexperimental/moxygen) - Meta (C++)
- [quiche-moq](https://github.com/google/quiche) - Google (C++)
- [libquicr](https://github.com/Quicr/libquicr) - Cisco (C++)
- [moqtransport](https://github.com/mengelbart/moqtransport) - TUM (Go)
- [moq](https://github.com/moq-dev/moq) - Luke Curley (Rust + TypeScript)
- [imquic](https://github.com/meetecho/imquic) - Meetecho (C)
- [MOQtail](https://github.com/moqtail/moqtail) - OzU (Rust + TypeScript)
- [moq-go](https://github.com/floatdrop/moq-go) - Vsevolod Strukchinsky (Go)
- [moqtopus](https://github.com/kota-yata/moqtopus) - Kota Yatagai (C++)
- [moq-web](https://github.com/Quicr/moq-web) - Cisco (Typescript)
- [qdroid](https://github.com/Quicr/qdroid) - Cisco (Kotlin , C++)
- [quicr-mac](https://github.com/Quicr/quicr-mac) - Cisco (swift, C++)
- [moqlivemock](https://github.com/Eyevinn/moqlivemock) - Eyevinn (Go)
- [xRelay](https://github.com/antgroup/xRelay) - Ant Group (C++)

### Inspiration

- [quic-interop-runner](https://github.com/quic-interop/quic-interop-runner) - The QUIC interop testing framework that inspired this project

## Contributing

Contributions welcome! Key areas:

1. **Add your implementation** - See [IMPLEMENTATIONS.md](./IMPLEMENTATIONS.md)
2. **Propose new test cases** - Follow the [test contribution process](./docs/tests/README.md)
3. **Build a test client** - See [docs/IMPLEMENTING-A-TEST-CLIENT.md](./docs/IMPLEMENTING-A-TEST-CLIENT.md)
4. **Improve tooling** - Better reporting, CI integration, etc.

## Acknowledgments

The initial implementation of this framework was generously supported by [Cloudflare](https://cloudflare.com).

## License

Licensed under either of:

- Apache License, Version 2.0 ([LICENSE-APACHE](LICENSE-APACHE))
- MIT License ([LICENSE-MIT](LICENSE-MIT))

at your option.
