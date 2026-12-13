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
