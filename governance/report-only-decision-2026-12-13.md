# Report-only decision, 13 December 2026

The maintainer explicitly instructed "bitte auf report only umstellen" after
review of the expired legacy DevSecOps blocking-risk deadline
(`2026-12-12T22:59:59Z`). This selects the nonblocking transition for
`joku-dev/ha-CPsWMS`; it does not extend that deadline or approve future blocking.

The released L1 baseline caller now explicitly passes
`governance_mode: report-only` for push, pull request and manual runs. The
supplemental DevSecOps Governance workflow also fixes its effective mode to
`report-only`, including manual runs. Architecture and measured L1 evidence
continue in their existing report-only modes.

Findings remain visible in reports, artifacts and central result intake. They
do not fail these governance gates. Execution errors, missing/corrupt evidence
and application tests retain their existing failure behavior. Branch protections,
baseline pins, policy rules and historic results remain unchanged.

This is a configuration decision, not a new successful assessment, evidence
approval, waiver, source approval or production release. The central follow-up
is GCR-2026-232 in `joku-dev/devsecops-governance-framework`. Reactivating blocking
requires technical readiness, accountable approval and a separate consumer change.

## Technical qualification follow-up

PR qualification run `49047118196` failed while building the application and
Neo4j images: Debian no longer offered the exact `libpcre2-8-0=10.46-1~deb13u2`
pin. The five Dockerfiles now select the security update
[`10.46-1~deb13u3`](https://packages.debian.org/en/trixie/libpcre2-8-0).
Other package pins, base-image digests, scanner execution, integrity checks and
failure criteria are preserved. The failed run remains evidence; this repair
does not accept its findings or make an incomplete build successful.

The successor run `49047420975` built and scanned the images but exposed
Docker's containerd identity format: `.Id` and Trivy ImageID identify an OCI
index instead of its image config. The collector and verifier now validate the
archived index/manifest SHA-256 chain, exact config and layer list, and tag
before accepting that engine ID. The separate config digest remains recorded.
Classic Docker archives retain their existing contract. Negative tests reject
wrong config/layers, tampered hashes, sizes, duplicate metadata and unrelated IDs.
This changes identity compatibility, not findings or integrity failure criteria.
