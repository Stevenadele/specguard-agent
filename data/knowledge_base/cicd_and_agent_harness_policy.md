# CI/CD Pipeline and Enterprise AI Agent Harness Policy

## Merge Request CI Quality Gates
Every merge request targeting a main or release branch must pass automated unit tests, Ruff or Clang-Tidy linting, SonarQube code quality checks maintaining under 3% duplicated lines on new code, and produce a green signed build artifact.

## AI Agent Sandbox and Tool-Calling Guardrails
Enterprise AI agents executing generated Python scripts or SQL diagnostic queries must operate inside network-disabled, AST- or keyword-validated sandboxes enforcing a wall-clock timeout of 5 seconds or less and zero write permissions to host filesystems.

## RAG Citation Grounding and Abstention Policy
Internal AI compliance review and knowledge Q&A assistants must attach verifiable `[doc_id:section]` source citations to every normative claim. When retrieval confidence falls below the configured threshold, the assistant must explicitly abstain rather than speculate.

## Prompt and Agent Regression Evaluation Gate
Any modification to system prompts, RAG chunking parameters, embedding models, or LLM routing thresholds must pass the automated Golden Dataset regression evaluation gate in CI without degrading citation accuracy or abstention rates.

## Container Image Hardening and Vulnerability Scan
Production Docker container images must execute under a non-root UID, pin base image digests for reproducible builds, and pass Trivy container vulnerability scanning with zero CRITICAL CVEs prior to registry promotion.

## Canary Deployment and Automated Rollback
New releases of online AI platform services must deploy to 10% canary traffic for a minimum 30-minute observation window. Any breach of the P99 latency budget or HTTP 5xx error rate exceeding 1% triggers immediate automated rollback.
