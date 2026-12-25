# Automotive Software Quality Specification (ASPICE SWE.4 / SWE.5)

## Unit Testing and Coverage Gate
All production modules in ADAS and vehicle control domains must maintain at least 80% line coverage and 75% branch coverage in automated unit tests before merging to the release branch. Skipping unit tests or bypassing coverage gates in CI is strictly prohibited.

## Static Analysis and Code Review
Every pull request must pass SonarQube or MISRA-C/Ruff static analysis with zero Critical or Blocker violations. At least two peer reviewers must approve safety-relevant changes, and all review comments must be resolved before merge.

## Bidirectional Traceability
Every software requirement must link bidirectionally to architectural design elements, source code modules, and verification test cases. Orphaned requirements without linked verification evidence fail release readiness audit.

## Defect Response SLA
CRITICAL defects affecting perception, braking, or telemetry ingestion must be triaged within 4 hours and assigned an owner immediately. HIGH severity defects must have a documented root-cause analysis within 24 hours.

## Regression Testing and Release Readiness
Automated nightly regression suites covering integration and HIL scenarios must achieve at least a 99% pass rate prior to release sign-off. Flaky tests failing intermittently must be quarantined and assigned a remediation ticket within 48 hours rather than silently retried indefinitely.

## Software Branching and Hotfix Governance
Direct commits to protected release branches are prohibited. Emergency cherry-pick hotfixes require explicit release manager sign-off, targeted smoke verification, and mandatory post-merge backport to the main development branch within 24 hours.

## Third-Party Open-Source License Compliance
Every build artifact must generate a machine-readable Software Bill of Materials (SBOM) in SPDX or CycloneDX format. Strong copyleft dependencies licensed under GPL or AGPL are strictly prohibited in embedded ECU firmware due to proprietary IP disclosure obligations.
