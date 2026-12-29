# ADR 0003: Use the published coda

- Status: accepted
- Date: 2026-12-19
- Supersedes: [ADR 0001](0001-vendored-library.md)

## Context

The integration carried its own HTTP client, decoder, and CLI as a generated
copy of `src/rouvy_api`. That code described about a dozen website addresses by
hand. [codapact-rouvy](https://github.com/mikejhill/codapact-rouvy) now defines
the whole website as an API contract and generates the client and command line
from it.

## Options

| Option | For | Against |
| --- | --- | --- |
| Keep the vendored library | No dependency on PyPI | Two descriptions of the same website to maintain |
| Vendor the generated coda | HACS installs stay self-contained | Large generated copy, and its Codapact runtime would have to be copied too |
| Require the coda from PyPI | One description; updates are a version bump | The coda must be published first; its client is synchronous |

## Decision

Require an exact `codapact-rouvy` version in `manifest.json`. `RouvyClient` runs
its calls in the executor and keeps only what is about Home Assistant: models,
validation, and error translation. The `rouvy-api` CLI and the library are
removed; the coda's CLI replaces them.

## Consequences

- A website change is fixed in the coda, then picked up here as a version bump.
- The manifest and the development environment must use the same coda version; a
  test checks it.
- Home Assistant installs the coda and its runtime when the integration is set up.
