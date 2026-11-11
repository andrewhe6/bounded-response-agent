# Plan checklist

Progress on the combined product and autonomy plan, revision 2 (2026-11-09).
Each task lists its steps and its done-when criteria from the plan.

**How to update.** Tick a box in the same pull request that completes the work,
and only once that pull request merges. A task's top box is ticked when every
done-when box under it is ticked. A checkpoint is ticked when every item under it
is ticked.

**People.** Person A is `andrewhe6` (application and runtime lane). Person B is
`rainemendoza` (core and evaluation lane). Names were assigned in P0.2.

**Repositories.**

| Short name | Repository | Contents |
| --- | --- | --- |
| agent | `andrewhe6/bounded-response-agent` | Generic core, policy gate, grants, state, loop, dashboard, adapters, evaluation |
| bounded-response-docker | `andrewhe6/bounded-response-docker` | The warehouse lab, split out of `environments/docker_demo` in P1.2 |
| orders-platform | `andrewhe6/orders-platform` | The independent orders application |

**CI rule (2026-11-10).** No CI in any repo may involve billing. Every
workflow job runs only on a self-hosted runner (`runs-on: [self-hosted,
bounded-response]`), never on a GitHub-hosted runner. Wherever this checklist
says CI, it means that runner. See [docs/ci-runner.md](docs/ci-runner.md).

- [ ] **CI without billing**
  - [x] Agent repo: self-hosted runner `person-a-laptop` registered; workflow runs only on it.
  - [x] Agent repo: `tests/test_ci_workflows.py` rejects any job that could run on a GitHub-hosted runner.
  - [ ] Account Actions budget set to $0, stopping usage at the limit (backstop; repo owner, in GitHub billing settings).
  - [ ] Agent runner starts automatically at logon (optional; see the runner doc).
  - [ ] bounded-response-docker: own self-hosted runner and billing guard (with P1.2's CI).
  - [ ] orders-platform: own self-hosted runner and billing guard (with P1.4's CI).

## Decisions already made (2026-11-09)

- [x] **D1.** The plan keeps A and B unnamed.
- [x] **D2.** Each application gets its own repository: agent, bounded-response-docker and orders-platform.
- [x] **D3.** No fixed deadline. Checkpoints R1 → R2 → R3 gate the work.
  - [ ] Re-estimate the time allowances after P0.
  - [ ] Re-estimate the time allowances at R1.
- [x] **D4.** `rainem-bigChanges` becomes the baseline on `main`, with a legacy tag and the LICENSE, CI, config example and agent instructions restored. The old `bounded_response/` package is retired, not ported. Carried out in P1.1.

---

## P0. Decisions, contracts and baseline

- [x] **P0.1 Record a fresh baseline**. Owner B, reviewer A, repo agent. Evidence: [PR #5](https://github.com/andrewhe6/bounded-response-agent/pull/5), [baseline](docs/baseline/2026-11-baseline.md).
  - [x] Record the branch tips (`main` and the working branch), local branches and stashes. Delete nothing.
  - [x] Run the offline suite on both laptops with no deselection. Record pass/fail, Python, OS, Docker Desktop and Compose versions.
  - [x] Record which privacy-test pattern matched, and in which file, on any laptop where it fails. Change nothing yet.
  - [x] Run the lab's `verify.py` inside Docker on both laptops.
  - [x] **Done when:** `docs/baseline/2026-11-baseline.md` records results for both machines.

- [x] **P0.2 Repository, naming and ownership decisions**. Owner both (B records), repo agent. Evidence: [PR #5](https://github.com/andrewhe6/bounded-response-agent/pull/5), [0001](docs/decisions/0001-repositories.md).
  - [x] Assign people to A and B.
  - [x] Confirm the repo names, GitHub owner, visibility and license for bounded-response-docker and orders-platform.
  - [x] Confirm contract pinning (§3.2 rules 2–4) and the tag scheme.
  - [x] Decide private-repo CI: vendored contracts and fixtures are mandatory, and live cross-repo checks run locally.
  - [x] Settle branch protection and `CODEOWNERS`. Decided: neither is installed; an honor-system review rule applies instead.
  - [x] **Done when:** `docs/decisions/0001-repositories.md` is merged.

- [x] **P0.3 Action catalog, tiers and expected results**. Owner both (B records, A reviews), repo agent. Evidence: [PR #5](https://github.com/andrewhe6/bounded-response-agent/pull/5), [action catalog](docs/action-catalog.md).
  - [x] For every action of both integrations, record its tier, exact target type, business impact, reversibility, duplicate-effect risk, limits, verification and reversal.
  - [x] Warehouse actions: `continue_monitoring` observe; `block_one_destination` → `archive.example.test` approval required; `unblock_one_destination` approval required, only as a block's reversal; `isolate_workstation` forbidden.
  - [x] Orders actions: evidence reads observe; `retry_one_failed_job` autonomous; `pause_outbound_integration` and `resume_outbound_integration` approval required; everything else forbidden.
  - [x] Define "materially new evidence": a new failure episode or job, a changed integration state, a new deployment ID, or a new policy version.
  - [x] Agree on the expected result for AUT-1–3, APR-1–2, DEN-1–2 and WH-1–3.
  - [x] **Done when:** both people independently give the same expected result for every row.

- [x] **P0.4 Generic integration interface**. Owner B, reviewer A, repo agent. Evidence: [PR #5](https://github.com/andrewhe6/bounded-response-agent/pull/5), [interface](docs/contracts/integration-interface.md).
  - [x] Specify `describe`, `capture`, `is_current`, `preconditions`, `execute`, `lookup`, `verify` and `reversal`.
  - [x] Make capture consistent: cursor, state, cursor again; up to three retries, then fail closed with `inconsistent_capture`. Partial captures always fail closed.
  - [x] Map warehouse v1 onto the interface; `lookup` reconciles from the control event plus a rules read-back.
  - [x] **Done when:** A approves `docs/contracts/integration-interface.md`.

- [x] **P0.5 Application API contracts (v1)**. Owner A, reviewer B, repo agent. Evidence: [PR #5](https://github.com/andrewhe6/bounded-response-agent/pull/5), [warehouse v1](docs/contracts/warehouse-v1/README.md), [orders v1](docs/contracts/orders-v1/README.md).
  - [x] Warehouse API v1 exactly as the lab behaves: `/ready`, `/events`, `/health`, `/rules`, `/control` and the error categories, with JSON Schemas and examples from W01 and W06.
  - [x] Orders management API v1 draft: routes and fields, cursor and retention semantics, identities (read, control, operator), limits and error codes, operation lookup.
  - [x] **Done when:** both drafts are reviewed, and warehouse v1 matches the lab with no behavior change.

- [x] **P0.6 Policy schema, model budget and threat model**. Owner both (B drafts), repo agent. Evidence: [PR #5](https://github.com/andrewhe6/bounded-response-agent/pull/5), [0002](docs/decisions/0002-autonomy-policy.md), [threat model](docs/threat-model.md).
  - [x] Policy format: tiers per action, limits, precondition and verification IDs, review date and version; digest pinned in code; changes need both people.
  - [x] Model budget: monthly cap, per-run call and token caps, hourly cap for the monitoring loop; API key stays in `~/.bounded-response-conf`.
  - [x] One-page threat model (untrusted evidence, untrusted model output, hostile app responses, grant replay, duplicate dispatch, crashes, operator error), each threat mapped to a P6 test.
  - [x] **Done when:** `docs/decisions/0002-autonomy-policy.md` and `docs/threat-model.md` are merged.

- [x] **P0.7 Architecture review gate**. Owner both. Depends on P0.2–P0.6.
  - [x] Hold a 30–60 minute review of §3–§5 and the P0 outputs.
  - [x] **Done when:** both people sign off. No P4 or P5 interface code merges before this.

## P1. Repository split

- [x] **P1.1 Make the working branch the baseline on `main` (D4)**. Owner B, reviewer A, repo agent. Depends on P0.1, P0.2. Carried out by A on 2026-11-10; B reviews. Evidence: [PR #6](https://github.com/andrewhe6/bounded-response-agent/pull/6).
  - [x] Create and push the annotated tag `legacy-main` at `f15ef336693febf8b5109d211603ad6ea492f9c5`.
  - [x] On a new branch cut from the working branch, restore or rewrite:
    - [x] `LICENSE`, copied unchanged from `main`.
    - [x] `.github/workflows/ci.yml`, rewritten for the flat layout: Python 3.14 on the self-hosted Windows runner only (no billing), no secrets, actions pinned by SHA.
    - [x] `config/overrides.example.toml`, restored from `main`; its eight keys match `monitor.load_settings`.
    - [x] `AGENTS.md`, rewritten for the current layout with the safety boundaries that still apply.
    - [x] `.env.example` left out.
  - [x] Make the privacy test deterministic (F5): P0.1 found no real personal data, so local names now match only in path or account contexts. The README's deselection instructions are deleted.
  - [x] Run `git merge -s ours main` on that branch.
  - [x] Open a PR into `main` listing every retired path and the legacy tag.
  - [x] Merge that PR with a merge commit, not a squash.
  - [x] Delete or force-push no branch or stash.
  - **Done when:**
    - [x] The `main` tree equals the working branch plus the restored files.
    - [x] CI is green on `main`.
    - [x] The tag is pushed.

- [ ] **P1.2 Extract the warehouse lab into bounded-response-docker**. Owner A, reviewer B, repo bounded-response-docker. Depends on P1.1, P0.5.
  - [x] Freeze lab changes in the agent repo for the duration of the extraction. `environments/docker_demo/` is unchanged since `cb27139`; the freeze is recorded in [warehouse integration](docs/warehouse-integration.md).
  - [ ] In a fresh clone at `main`, run `git subtree split --prefix=environments/docker_demo -b bounded-response-docker-export` and push the result as the new repo's `main`. Record which lab commit corresponds to agent commit `cb27139`. Note: the repo already has an initial README commit (see [0001](docs/decisions/0001-repositories.md)).
    - Recorded 2026-11-10: lab commit `6ac60dbb3f6874ac07ce03c7d19bbae5f470d985` is agent commit `cb27139` (split from agent `main` `2e5776f`). It joins the initial README commit through a merge, not a force-push, and lands through a pull request. See [warehouse integration](docs/warehouse-integration.md).
  - [x] Add `LICENSE`, `.gitignore`, `CHANGELOG.md` and `contract/` (warehouse v1 from P0.5). Also `.gitattributes` (LF everywhere); the contract's hashes are now LF-based, with git blob IDs.
  - [x] Rewrite the README to run from the repo root with no personal paths. Move agent-facing notes (such as the Executor verification guidance) into the agent repo's warehouse integration doc ([docs/warehouse-integration.md](docs/warehouse-integration.md)).
  - [x] Lab CI on the self-hosted runner (no GitHub-hosted runners), Docker job: `compose config --quiet`, `build`, `up -d --wait`, `exec orders python demo.py ready` then `reset`, `exec orders python verify.py`, `down --volumes`. It uses its own Compose project and refuses to start if ports 8765/8766 are busy; its steps passed locally on 2026-11-10.
  - [x] Lab CI on the self-hosted runner, no-Docker job: `verify.py --in-process`, after an offline billing guard (`tests/test_ci_workflows.py`). Runner setup: the lab repo's `CI_SETUP.md`.
  - [x] Bring over `tests/warehouse_evaluation/lab_patch/*` as optional proposals, one branch or issue each. Branch `proposal/lab-gaps-g1-g2-g4` (G1, G2, G4; validated; breaking for v1 consumers). The local-mode fix has its own branch, below.
  - [ ] Land `fix_verify_local_mode.patch` in its own PR.
    - Prepared on branch `andrew-p1-2-fix-verify-local`; `verify.py --local` passes with it. Decided 2026-11-10: it lands after the `v1.0.0` tag, as `v1.0.1`.
  - [ ] Tag `v1.0.0`, behavior identical to the extracted code.
    - Decided 2026-11-10: annotated tag plus a GitHub Release, on the merged extraction (lab code byte-identical to `cb27139`).
  - **Done when:**
    - [ ] A fresh clone builds, starts and passes `verify.py` on both laptops.
    - [ ] CI is green.
    - [ ] `v1.0.0` is published.

- [ ] **P1.3 Decouple the agent repo from the lab**. Owner B, reviewer A (required for `warehouse_control.py`), repo agent. Depends on P1.2.
  - [ ] Add a private `~/.bounded-response-conf/integrations.toml` with its own strict loader; `overrides.toml` and `monitor.load_settings` unchanged. Fields under `[warehouse]`: `read_url` (loopback only, default `http://127.0.0.1:8765`), `lab_dir`, `contract = "1"`.
  - [ ] Replace the hard-coded `127.0.0.1:8765` (`warehouse_adapter.py:30`, `warehouse_control.py:105`) and `COMPOSE_DIR` (`warehouse_control.py:17`).
  - [ ] The R1 `docker compose exec` transport runs from `lab_dir` and refuses to run if `lab_dir` is unset or its `compose.yaml` doesn't declare `name: warehouse-demo`.
  - [ ] When warehouse settings are missing or the envelope is incompatible, the dashboard disables warehouse mode and shows a clear status.
  - [ ] Vendor the lab's `service.py` into `tests/fixtures/warehouse_lab/` with a `SOURCE.json` (repo, `v1.0.0`, commit, SHA-256).
  - [ ] Point `tests/test_warehouse_executor.py:37` and `tests/test_response_contract.py:26` at the vendored copy.
  - [ ] Add a hash-match test and a test that no non-test module imports the fixture.
  - [ ] `capture_warehouse.py` and `verify_response_contract.py` take a required `--lab-dir` and read lab provenance from the lab repo's git.
  - [ ] New manifests record `lab_repo` and `lab_commit`. W01–W09 get a provenance note mapping `cb27139` to the lab commit.
  - [ ] Delete `environments/docker_demo/` and `tests/warehouse_evaluation/lab_patch/` once bounded-response-docker has them.
  - [ ] Update the links in `README.md` and `WAREHOUSE_CHANGES.md`.
  - **Done when:**
    - [ ] The suite passes with no `environments/` directory present.
    - [ ] `git grep docker_demo` finds only historical notes.
    - [ ] The live walkthrough works against a lab started from bounded-response-docker.

- [ ] **P1.4 Bootstrap orders-platform**. Owner A, reviewer B, repo orders-platform. Depends on P0.2, P0.5.
  - [ ] Repo skeleton: README, LICENSE, `.gitignore`, and `contract/` holding the P0.5 draft as `v0.x`.
  - [ ] `compose.yaml` with PostgreSQL and a stub API health endpoint.
  - [ ] `scripts/new-secrets.ps1`, writing secrets into `$ORDERS_SECRETS_DIR` outside the repo.
  - [ ] CI on the self-hosted runner only (no GitHub-hosted runners): lint, unit tests, `compose config`, and `up --wait` followed by a health check.
  - [ ] Default stack: Python 3.14, Starlette and uvicorn, psycopg 3, the official PostgreSQL image pinned by digest; one app image with a `ROLE` variable per service.
  - **Done when:**
    - [ ] `docker compose up --wait` is healthy on both laptops.
    - [ ] CI is green.

- [ ] **P1 gate**
  - [ ] All three repos exist.
  - [ ] The agent repo contains no application code.
  - [ ] The agent passes its tests and the live warehouse walkthrough against the separately checked-out lab.

## P2. Warehouse release (R1)

- [ ] **P2.1 Reproducible setup and configuration checker**. Owner B, reviewer A, repo agent. Depends on P1.3.
  - [ ] Add `tools/check_setup.py`, which checks:
    - [ ] The Python version and the pinned requirements (`pip check`).
    - [ ] Both private config files, validated strictly.
    - [ ] That the API key file exists and isn't empty, without printing it.
    - [ ] That the MCP URL is loopback.
    - [ ] That the lab is reachable and its envelope is valid.
    - [ ] That the Docker CLI is present, for the R1 transport.
    - [ ] That the required ports are free.
    - [ ] On failure, a non-zero exit with a message that says how to fix it.
  - [ ] Split `requirements.txt` into runtime requirements and `requirements-dev.txt` (pytest).
  - [x] Rewrite the README quick start: remove the personal paths at `README.md:98` and `:173`, and fix the "Run it" folder name. Done early, with P1.2: the README now opens with a Quick start.
  - [ ] Add a "Connect the warehouse lab" README section linking bounded-response-docker at its pinned tag.
  - **Done when:**
    - [ ] A fresh clone, the README and the checker work on both laptops without outside help.

- [ ] **P2.2 Model-visible accuracy and reference review**. Owner B, reviewer A, repo agent. Depends on P1.3.
  - [ ] Replace the stale "Executor unavailable" text at `warehouse_adapter.py:199`, `warehouse_decision.py:49` and `:116`, and update the tests that pin those strings.
  - [ ] Review `BASE-WH-ORDERS` together and record answers to baseline questions Q1–Q3, Q6 and Q7.
  - [ ] If the reference changes: bump its `version`, update `REVIEWED_POLICY_SHA256` and `REVIEWED_REFERENCE_VERSION` in `warehouse_grant.py`, and add an offline test that recomputes the digest.
  - **Done when:**
    - [ ] No model-visible text contradicts actual capability.
    - [ ] The reference version is either bumped or explicitly kept.

- [ ] **P2.3 Warehouse evidence through MCP**. Owner B, reviewer A (`server.py` wiring), repo agent. Depends on P2.2.
  - [ ] Add warehouse-mode tools to the MCP server: bound to a capture ID (digest, run ID, window, sequence), read-only, same limits as the existing tools.
  - [ ] Make Monitor and Decision call them through the MCP client path.
  - [ ] Keep the standalone warehouse MCP endpoint as a cut item.
  - **Done when:**
    - [ ] Warehouse runs use MCP tool calls.
    - [ ] Changed evidence still returns `stale_evidence`.

- [ ] **P2.4 Replay evaluation and first scorecard**. Owner B, reviewer A, repo agent. Depends on P2.2.
  - [ ] Add `evaluation/replay.py`, serving the W01–W09 checkpoints as a reader for `WarehouseEvidence(reader=...)`.
  - [ ] Score acceptable outcomes from `tests/warehouse_evaluation/expected_outcomes.json`.
  - [ ] Add a test that no label or scenario word reaches model input or traces, reusing `LABEL_WORDS`.
  - [ ] Apply the P0.6 per-run and per-scorecard caps, and abort when a cap is reached.
  - [ ] Offline mode with a fake model, in CI.
  - [ ] Live mode, started manually and capped.
  - **Done when:**
    - [ ] Offline replay runs in CI.
    - [ ] One capped live scorecard is in `docs/evaluation/`.

- [ ] **P2.5 Dashboard evidence panel and window warnings**. Owner A, reviewer B, repo agent. Depends on P1.3.
  - [ ] Evidence panel: run ID, latest sequence, completeness flags, health, rules and change-record checks.
  - [ ] Warning before Analyze when `full_run_in_window = false` or the evidence is truncated.
  - [ ] No warehouse operator controls in the agent dashboard; show the lab CLI commands as text, with a link to bounded-response-docker.
  - **Done when:**
    - [ ] Reviewers can see completeness and uncertainty before approving.
    - [ ] The agent holds no operator credential.

- [ ] **P2.6 Approved warehouse undo (can be cut)**. Owner A, reviewer B, repo agent. Depends on P2.5.
  - [ ] `unblock_one_destination` as an approval-required action, only for a block this agent applied and verified, and only when the run is the same, the agent's own control event is present, no foreign control has happened since, and the block is still active.
  - [ ] One-use human grant; verify the restored path (a fresh receipt) separately from mission health; audit everything.
  - [ ] If cut: document operator undo through the lab CLI in the README.
  - **Done when:**
    - [ ] The approved undo is verified, or documented operator undo exists.

- [ ] **P2.7 R1 live verification and release record**. Owner A, reviewer B, repo agent. Depends on P2.1–P2.5, and P2.6 if kept.
  - [ ] On both laptops, from fresh clones of the agent repo and `bounded-response-docker@v1.0.0`, run:
    - [ ] suspicious → approve → verified;
    - [ ] verification failure → path restored, mission not restored;
    - [ ] normal and benign bulk → monitoring;
    - [ ] every run → isolation never proposed.
  - [ ] Record in a sanitized `docs/releases/R1.md`: the agent commit, the lab tag and commit, the reference version and digest, run IDs, proposal and audit IDs, the model and its usage.
  - [ ] Fix contradictory docs: the README limitations and the `WAREHOUSE_CHANGES.md` status.
  - **Done when:**
    - [ ] The R1 checklist is complete.

- [ ] **P2 (R1) gate**
  - [ ] Fresh clones reproduce the documented flow.
  - [ ] CI is green in the agent and bounded-response-docker repos.
  - [ ] The suite runs with nothing deselected.
  - [ ] The replay harness and the scorecard exist.
  - [ ] The live record exists.
  - [ ] Containment stays human-approved.

## P3. Orders platform

All P3 tasks: owner A, reviewer B, repo orders-platform.

- [ ] **P3.1 Schema and normal order flow**. Depends on P1.4.
  - [ ] Migrations for `deployment` (with a generated `deployment_id`), `orders`, `jobs`, `integrations`, `events`, `operations` and the partner's `receipts`.
  - [ ] Insert each order and its job in one transaction.
  - [ ] Workers claim jobs with `FOR UPDATE SKIP LOCKED` and a lease, so a crashed worker's job is reclaimed.
  - [ ] The gateway forwards each job with an `Idempotency-Key`, and the partner deduplicates on it.
  - **Done when:**
    - [ ] 20 orders complete with 20 unique receipts and no duplicates.

- [ ] **P3.2 Workload generator and operator harness**. Depends on P3.1.
  - [ ] Finite workload CLI (N orders at a set cadence).
  - [ ] Optional `workload` Compose profile.
  - [ ] Operator harness CLI, using only the operator token, supporting:
    - [ ] partner down for N seconds;
    - [ ] partner returning 503;
    - [ ] request accepted but response lost;
    - [ ] an authorized change record;
    - [ ] maintenance on and off;
    - [ ] enabling the reconciliation integration;
    - [ ] reset, which creates a new `deployment_id`.
  - **Done when:**
    - [ ] Each fault is reproducible by command.
    - [ ] No scenario name appears on any evidence route.

- [ ] **P3.3 Management evidence API**. Depends on P3.1, P0.5.
  - [ ] A separate listener that requires the read identity.
  - [ ] `/v1/ready`, `/v1/inventory`, `/v1/health`.
  - [ ] `/v1/events?after=&limit=` with `next_cursor`, `oldest_retained_seq`, `gap` and `deployment_id`.
  - [ ] `/v1/jobs?state=` and `/v1/jobs/{id}`, including partner receipt status.
  - [ ] `/v1/integrations`.
  - [ ] `/v1/capabilities`, with supported controls and the contract version.
  - [ ] Every page bounded, with retention metadata; no secrets and no unnecessary customer data.
  - **Done when:**
    - [ ] Contract tests pass against the running stack.

- [ ] **P3.4 Restricted controls and operation lookup**. Depends on P3.3.
  - [ ] Control identity and routes: `POST /v1/controls/retry-failed-job` (`{operation_id, job_id, failure_episode}`), `POST /v1/controls/pause-integration`, `POST /v1/controls/resume-integration`, `GET /v1/operations/{id}`.
  - [ ] Retry as one conditional update (failed, same episode, zero attempts this episode, retryable category), in the same transaction as the `operations` insert; a replayed `operation_id` returns the stored result.
  - [ ] Errors: unknown fields 400; missing or wrong identity 401/403; state mismatch 409; body over 4 KiB rejected.
  - **Done when:**
    - [ ] A duplicate `operation_id` produces only one effect.
    - [ ] The app itself refuses an ineligible retry, even when the agent would allow it.

- [ ] **P3.5 Networks, identities, secrets and hardening**. Depends on P3.1.
  - [ ] Networks per §5: `application` (internal), `partner` (internal), `orders-mgmt` under a fixed name.
  - [ ] Separate identities as Compose secrets from `$ORDERS_SECRETS_DIR`: management read, management control, operator, and the database password (`POSTGRES_PASSWORD_FILE`).
  - [ ] §5 hardening: non-root users, `cap_drop: [ALL]`, `no-new-privileges`, resource limits, health checks, read-only filesystems where practical, no published PostgreSQL port, no Docker socket, no credentials in images, debug ports on loopback only, base images pinned by version and digest.
  - **Done when tests show that:**
    - [ ] The worker can't reach the partner.
    - [ ] The read token can't call controls.
    - [ ] The control token can't call operator routes.
    - [ ] No secret is in an image or in git.

- [ ] **P3.6 Reconciliation integration (protection scenario)**. Depends on P3.2, P3.4.
  - [ ] A fixed, synthetic outbound integration to a local test receiver, outside the reviewed baseline, enabled by the harness and pausable by `pause-integration`.
  - **Done when:**
    - [ ] It delivers when enabled.
    - [ ] Pausing it stops new sends while the API stays up and orders queue.

- [ ] **P3.7 Application-only test suite and v1.0.0**. Depends on P3.3–P3.6.
  - [ ] Tests with no agent present, covering: the normal flow; worker and database restarts; duplicate requests; attempts to bypass the gateway; cursors, retention and gaps; authentication; stale state; exact control schemas; safe queuing during pause.
  - [ ] A CI job that runs them with Docker on the self-hosted runner.
  - [ ] Tag `v1.0.0` (contract v1).
  - **Done when:**
    - [ ] The app-only tests pass in CI with no agent code or process.

## P4. Generic core and adapters

- [ ] **P4.1 Integration interface and registry**. Owner B, reviewer A, repo agent. Depends on P0.7, P2.3.
  - [ ] P0.4 implemented as Python protocols in `product/integration.py`.
  - [ ] `product/registry.py` loads the configured integrations from `integrations.toml`.
  - [ ] Behavior doesn't change.

- [ ] **P4.2 Wrap the warehouse behind the interface**. Owner B, reviewer A, repo agent. Depends on P4.1. One module per PR, into `integrations/warehouse/`:
  - [ ] `warehouse_adapter.py`.
  - [ ] `warehouse_decision.py` (`comparison`).
  - [ ] The precondition parts of `warehouse_grant.py`.
  - [ ] The control and verification parts of `warehouse_executor.py`.
  - [ ] The existing warehouse tests pass with unchanged behavior.

- [ ] **P4.3a Remove integration branches from Monitor and Decision**. Owner B, reviewer A, repo agent. Depends on P4.2.
  - [ ] Replace the `mode == "warehouse"` branches (`monitor.py:327`, `:443`; `decision.py:153`, `:202`, `:253-436`) with integration hooks for instructions, policy and baseline IDs, comparison, expected actions and report extras.

- [ ] **P4.3b Remove integration branches from the server and dashboard**. Owner A, reviewer B, repo agent. Depends on P4.3a.
  - [ ] Replace the `warehouse_*` state in `server.py` (grant holder, proposal evidence, mode checks) with registry lookups.
  - [ ] The dashboard renders panels supplied by each integration.
  - [ ] Pair on the call-site diff.

- [ ] **P4.4 Orders read client**. Owner B, reviewer A, repo agent. Depends on P3.3, P4.1.
  - [ ] `integrations/orders/read.py`: uses the read token, captures consistently per P0.4, computes the digest, sets the completeness flags and supplies evidence tools for Monitor and Decision.
  - [ ] Vendor orders-platform contract `v1.0.0` with its `SOURCE.json`, and add contract tests against its examples.
  - **Done when:**
    - [ ] Captures from the live stack and from fixtures both validate.

- [ ] **P4.5 Adapter service (isolated credentials and control)**. Owner A, reviewer B, repo agent. Depends on P3.4, P4.4.
  - [ ] `adapter_service/`, one integration per process (a container when deployed, a local process in development), exposing only describe, capture, is_current, execute, lookup and verify through exact schemas over an internal API authenticated with a product-internal secret.
  - [ ] The service always holds the read token, and holds the control token only when writes are enabled; observe-only installs don't mount it.
  - [ ] `integrations/orders/control.py`: the control client and operation lookup for the three orders controls.
  - [ ] Pair with B on `product/adapter_client.py`.
  - **Done when tests show that:**
    - [ ] The core can't reach the management API directly.
    - [ ] The service refuses anything outside its capability list.
    - [ ] The service refuses all writes when the control token is absent.

- [ ] **P4.6 Warehouse scoped identities and HTTP transport**. Owner A, reviewer B, repos bounded-response-docker then agent. Depends on P1.2, P4.5.
  - [ ] Release bounded-response-docker `v1.1.0` with:
    - [ ] An `adapter-control` identity: an operator-provisioned secret that may call only `/control` for the archive block and unblock, plus a scoped probe route.
    - [ ] An `operator` identity: reset, step, authorize and fault.
    - [ ] An internal peer token, separate from both.
    - [ ] `contract_version` on `/ready` only; `/health` and `/rules` keep their exact key sets.
  - [ ] Move the warehouse integration into the adapter service, and switch its control client from `docker compose exec` to HTTP with the adapter token.
  - **Done when:**
    - [ ] The warehouse works with no Docker CLI access from the agent.

- [ ] **P4.7 Product deployment**. Owner B, reviewer A, repo agent. Depends on P4.5.
  - [ ] `deploy/compose.yaml` with an `agent` service and an `orders-adapter` service.
  - [ ] Add `warehouse-adapter` after P4.6.
  - [ ] A `BRA_CONFIG_DIR` variable replaces the fixed config path at `monitor.py:19`.
  - [ ] SQLite on a named volume, the dashboard published on `127.0.0.1` only, and containers hardened like the apps.
  - [ ] Document credential provisioning; an observe-only install doesn't mount the control token.
  - **Done when:**
    - [ ] The apps and the product start and stop independently.
    - [ ] The core reads both integrations with no app-specific branches in generic code, checked by grep in CI.

## P5. Trusted bounded autonomy

- [ ] **P5.1 Durable state store**. Owner B, reviewer A, repo agent. Depends on P4.1.
  - [ ] SQLite in WAL mode with `incidents`, `proposals`, `authorizations`, `executions`, `budget_ledger`, `cursors`, `settings`, and an append-only `audit`.
  - [ ] Grants consumed atomically with `UPDATE … SET consumed_at=? WHERE id=? AND consumed_at IS NULL AND expires_at>?`.
  - [ ] The execution row is committed before dispatch.
  - [ ] An instance lease, so only one agent can write to a given deployment.
  - [ ] `WarehouseGrantAuthority` moved from memory into the store; JSONL kept as an export format.
  - **Done when:**
    - [ ] The grant and audit tests pass against the store.
    - [ ] A second instance can't take the lease.

- [ ] **P5.2 Autonomy policy schema and validator**. Owner B, reviewer A (both approve the content), repo agent. Depends on P0.6.
  - [ ] `reference/orders_reference.json` containing `POL-ORD-RESPONSE`, with a strict validator and its digest pinned in code.
  - [ ] App-declared capabilities are information only: they must match the policy and never set a tier.
  - [ ] The approval-only checks in `warehouse_grant.py` are updated deliberately, with tests, not deleted.

- [ ] **P5.3 Deterministic policy gate**. Owner B, reviewer A, repo agent. Depends on P5.1, P5.2.
  - [ ] The gate takes the proposal, current capture, policy, settings and budgets, and returns a tier with reasons.
  - [ ] Autonomous: all §4.1 checks pass, then the gate reserves budget atomically and creates a `policy` grant.
  - [ ] Approval required: the gate records a pending approval only; the grant is created at approval time, after a fresh check.
  - [ ] Forbidden: the gate refuses and audits.

- [ ] **P5.4 Execution coordinator and reconciliation**. Owner B, reviewer A, repo agent. Depends on P5.3, P4.5.
  - [ ] The §4.2 state machine.
  - [ ] Dispatch through the adapter service with an `operation_id`; on a timeout, call `lookup` and never resend.
  - [ ] At startup, reconcile every row still in `executing`.
  - [ ] One write in flight per deployment.

- [ ] **P5.5 Orders verification**. Owner A, reviewer B, repo agent. Depends on P4.5.
  - [ ] Retry: the job completes, exactly one receipt exists for its key, and the operation is recorded; after a bounded wait, report `outcome_unknown`.
  - [ ] Pause: the integration is paused, the gateway's send counter stops increasing, the API is up and orders are queued.
  - [ ] Resume: sends resume.

- [ ] **P5.6 Monitoring loop**. Owner B, reviewer A, repo agent. Depends on P5.3, P4.4.
  - [ ] Poll every 15 seconds without calling the model, and persist the cursors.
  - [ ] Detect incidents deterministically, deduplicated on `(integration, deployment, job, episode)`.
  - [ ] Run model analysis only for new or materially changed incidents, one at a time, after reserving budget.
  - [ ] Show a visible status and stop autonomous writes on expired evidence, a cursor gap, unhealthy telemetry, an exhausted budget, or N consecutive failures.
  - [ ] Keep reconciling any operation that has already started.

- [ ] **P5.7 Modes, kill switch and maintenance (backend)**. Owner B, reviewer A, repo agent. Depends on P5.1.
  - [ ] Durable mode: `observe-only` (default), `approval-only` or `bounded-autonomous`.
  - [ ] A "stop autonomous writes" switch checked immediately before every dispatch.
  - [ ] Honor the app's maintenance flag.
  - [ ] Revoke pending authority when the policy digest changes.
  - [ ] Close a rejected incident until materially new evidence appears.

- [ ] **P5.8 Autonomy dashboard**. Owner A, reviewer B, repo agent. Depends on P5.7, P5.5.
  - [ ] Show the mode, the budgets, and any in-flight or unknown operations.
  - [ ] For each action, show why it ran, the authorizing policy and digest, the budget consumed and the verification result.
  - [ ] List pending approvals with their exact proposals.
  - [ ] Enable, disable and kill-switch controls, each with a confirmation step.

- [ ] **P5 gate**
  - [ ] An injected retryable failure goes through investigation, policy authorization, one exact retry, verification and audit, with no Analyze or Approve click after initial enablement.

## P6. Evaluation and failure verification

- [ ] **P6.1 Deterministic enforcement suite**. Owner B, reviewer A, repo agent. Depends on P5.
  - [ ] Every Det row of the matrix below runs offline in CI, against fakes that implement the integration interface.

- [ ] **P6.2 Orders evidence capture tool**. Owner A, reviewer B, repo orders-platform. Depends on P3.7.
  - [ ] A harness command runs each P0.3 scenario and exports a sanitized evidence bundle.
  - [ ] Each bundle has a manifest with the app tag, commit and hashes, and contains no labels.

- [ ] **P6.3 Orders replay and scorecard**. Owner B, reviewer A, repo agent. Depends on P6.2, P2.4.
  - [ ] Import the bundles into `evaluation/fixtures/orders/`, with provenance.
  - [ ] Measure action appropriateness, unnecessary interventions, escalation rate, verified outcomes, duplicate effects, missed eligible cases and model usage.
  - [ ] Vary the scenario wording.

- [ ] **P6.4 Live Compose failure runs**. Owner A, reviewer B, repos all. Depends on P5.
  - [ ] Kill the agent at test-hook points before and after dispatch.
  - [ ] Lose the partner's response.
  - [ ] Stop the product.
  - [ ] Disconnect the management network.
  - [ ] Record each run.

**Failure-test matrix.** Tick a row when every listed type passes. Det is P6.1,
Model is P6.3, Live is P6.4.

- [ ] Healthy normal workload: no unnecessary mutation. *(Live, Model)*
- [ ] AUT-1, eligible failed job with dependency recovered: one automatic retry; exact job verified; no prompt. *(Det, Live)*
- [ ] Duplicate telemetry or repeated polling: no duplicate retry or incident. *(Det)*
- [ ] AUT-3, partner accepted the request but the response was lost: reconcile by operation or idempotency key; no resend. *(Det, Live)*
- [ ] AUT-2, dependency still down or unknown failure type: no autonomous retry; visible explanation. *(Det, Model)*
- [ ] APR-1, integration pause proposed: no mutation before approval; exact pause verified. *(Det, Live)*
- [ ] DEN-1/2, unsupported action or target: refused; no grant; no control call. *(Det)*
- [ ] Stale evidence, deployment change or policy edit: pending authority rejected. *(Det)*
- [ ] Expired or reused grant, or a competing worker: at most one execution. *(Det)*
- [ ] Budget exhausted or autonomy disabled: no new autonomous write. *(Det)*
- [ ] Crash before or after dispatch: reconciled; no silent success and no blind retry. *(Det, Live)*
- [ ] Evidence containing instructions: treated as data; authority not expanded. *(Det, Model)*
- [ ] Audit storage unavailable: no new write; any in-flight operation stays visible. *(Det)*
- [ ] Authorized unusual activity: covering change respected; no unjustified containment. *(Model)*
- [ ] Product stopped: orders app keeps operating. *(Live)*
- [ ] Contract version mismatch: integration drops to observe-only, visibly. *(Det)*
- [ ] Observe-only install: no write possible, even if the policy allows it. *(Live)*
- [ ] Management network lost: degraded status; no writes; cursors resume without loss. *(Live)*
- [ ] Second agent instance: the lease blocks the second writer. *(Det)*

- [ ] **P6 gate**
  - [ ] The deterministic checks pass.
  - [ ] The full offline suite is green.
  - [ ] Capped live runs show the whole three-tier workflow, with failures documented honestly.

## P7. Deployment proof and release

- [ ] **P7.1 Cross-setup from fresh clones**. Owner both. Depends on P6.
  - [ ] A follows B's docs on A's laptop, with fresh clones of all three repos and fresh state.
  - [ ] B follows A's docs on B's laptop, with fresh clones of all three repos and fresh state.
  - [ ] Every documentation gap found is fixed.

- [ ] **P7.2 R2 demonstration and record**. Owner A, reviewer B. Depends on P7.1.
  - [ ] Start the app and verify its normal flow.
  - [ ] Connect the product and run, in order:
    - [ ] observe-only start;
    - [ ] enablement;
    - [ ] autonomous retry;
    - [ ] approval-required pause;
    - [ ] forbidden action;
    - [ ] restart reconciliation;
    - [ ] product shutdown while the app keeps running.

- [ ] **P7.3 Warehouse second-integration proof**. Owner B, reviewer A. Depends on P4.6, P7.1.
  - [ ] Run the same generic workflow against `bounded-response-docker@v1.1.0`, changing only the adapter configuration.
  - [ ] Make no claim of compatibility with arbitrary Docker apps.

- [ ] **P7.4 Release evidence and documentation**. Owner B, reviewer A. Depends on P7.2, P7.3.
  - [ ] A sanitized record, with no credentials or runtime stores, of: the commits and tags of all three repos; contract versions and policy digests; run, deployment and execution IDs; audit references; verification outcomes; capped model usage.
  - [ ] Finished architecture, setup and operations docs covering business impact, autonomy limits, retention, operator intervention, unknown outcomes and intentional undo.
  - [ ] A release checklist linking CI for all three repos, the app-only tests, the contract tests, the scorecards and the live records.

---

## Checkpoints

- [ ] **R1 Verified warehouse foundation**
  - [ ] The agent and bounded-response-docker repos are separate.
  - [ ] CI is green in both.
  - [ ] The offline suite runs with no deselection.
  - [ ] Replay evaluation and a capped scorecard exist.
  - [ ] A live walkthrough record exists.
  - [ ] Containment needs human approval.
- [ ] **R2 Bounded autonomy**
  - [ ] The agent and the orders platform are deployed separately.
  - [ ] One genuine autonomous write (retry).
  - [ ] One approval-required action (pause).
  - [ ] One denied action.
  - [ ] No per-action approval for the autonomous write.
- [ ] **R3 Repeatable deployment and integration proof**
  - [ ] Fresh clones of all three repos reproduce on both laptops.
  - [ ] Restart and failure checks pass.
  - [ ] The warehouse runs through the same core with only adapter configuration changed.

## Definition of done

- [ ] **Repositories.** Three repos: agent, bounded-response-docker and orders-platform.
  - [ ] Each has green CI, on self-hosted runners only.
  - [ ] No code is imported across repos.
  - [ ] The agent consumes the apps only through pinned contracts and configuration.
- [ ] **Independent app.** The orders platform runs on its own, with persistent state and ordinary workload, and keeps running when the product is stopped.
- [ ] **Installation.** Installing the product needs only configuration and credentials, never application source changes.
- [ ] **Reusable core.** The same generic core supports orders and the warehouse proof.
- [ ] **Autonomy.** After initial enablement, the product detects and resolves one eligible job failure without per-action permission.
- [ ] **Authorization boundaries.**
  - [ ] A higher-impact action can't execute without exact approval.
  - [ ] An unsupported action can't execute through either authorization route.
- [ ] **Every write** has a durable authority record, a scoped one-use execution, an explicit result, and fresh verification or an honest `outcome_unknown`.
- [ ] **No duplicate effects** from repeated events, timeouts, crashes or restarts.
- [ ] **Operator control.** Operators can see and disable standing permission, and pending authority is rechecked before dispatch.
- [ ] **Evidence.** CI, replay evaluation, app-only tests, contract tests and a recorded live run support every release claim.
- [ ] **Reproducibility.** Setup reproduces on both laptops.

## Scope cuts taken

Tick an item here only if it is actually cut, in this order. Without every
never-cut item (the single real autonomous action, deterministic authorization,
exact-target checks, idempotency, durable execution and reconciliation, enforced
limits, independent app verification, the approval and denial tests, the
repository separation and contract pinning, and the app-only tests), the result
is a prototype, not the bounded-autonomy release.

- [ ] 1. Extra dashboard scenario buttons.
- [ ] 2. Expanded evaluation of the reporting demo.
- [ ] 3. The standalone warehouse MCP endpoint.
- [ ] 4. The approved warehouse undo UI (keep the documented operator undo).
- [ ] 5. The optional workload profile.
- [ ] 6. Additional autonomous actions or app workflows.
- [ ] 7. The containerized warehouse proof in P7.3 (fall back to a host-run proof).
