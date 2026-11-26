# Warehouse lab evidence and baseline package

Version `0.1.0-proposal`. Evidence package for **joint review**. Nothing in this folder
is loaded by the server, MCP, Investigation, Response, Executor or `ReferenceStore`, and no agent, policy,
MCP or lab file was changed to produce it. Warehouse runs load
[reference/warehouse_reference.json](../../reference/warehouse_reference.json) instead: schema v1,
reviewed policy `POL-WH-RESPONSE`, provisional baseline `BASE-WH-ORDERS`.

## Contents

| Path | What it is |
|---|---|
| [evidence/manifest.json](evidence/manifest.json) | Provenance and integrity data: source commit, lab file hashes, a container-code match flag, Docker image IDs, the read interface, every captured file with its request and hashes, and a neutral summary of each checkpoint |
| `evidence/W01` … `evidence/W09` | One folder per lab run, named by a neutral capture-order label. Each checkpoint folder (`NN-<name>`) holds the exact `/events`, `/health` and `/rules` responses. |
| `evidence/W*/NOTES.md` | Short neutral notes on what the read APIs showed, citing event IDs |
| [evidence/W07/01-initial/events-limit-5.json](evidence/W07/01-initial/events-limit-5.json) | The short, truncated event view used as the incomplete-evidence case |
| [baseline/warehouse_baseline_proposal.md](baseline/warehouse_baseline_proposal.md) | The proposed baseline. It covers repeatability, conditions with their supporting fields, mission dependencies, an ambiguity table, a v1 schema mapping, a comparison with the earlier draft, and open questions. |
| [baseline/warehouse_reference.proposed.json](baseline/warehouse_reference.proposed.json) | Proposed warehouse reference data: assets, baseline, behaviour guides and a draft policy. It is an optional schema v2 draft and is not loaded. Its draft policy is superseded by the reviewed `POL-WH-RESPONSE`. |

The map from labels to lab commands, the operator-side truth, and the expected Investigation, Response
and Executor conclusions are kept apart in `tests/warehouse_evaluation/`, on purpose.

## Evidence interface

Captures use the lab's structured read API on `127.0.0.1:8765`, the interface the future adapter will
consume. They do not use container logs.

- `GET /events?limit=100&run_id=<run_id>`
- `GET /health`
- `GET /rules`

Every full view returned `truncated: false` and `dropped_events: 0`, so it holds the whole run. Each
JSON file is the parsed response re-serialized with two-space indentation. In the manifest,
`response_sha256` is the digest of the exact response bytes, which equal the compact JSON
serialization of the file. `sha256_lf` is the digest of the saved file with LF line endings.

## Provenance

W01–W09 were captured on 2026-11-09 from agent commit `cb27139`, whose lab code was then in this
repository's `environments/docker_demo/` folder. That code now lives in
[bounded-response-docker](https://github.com/andrewhe6/bounded-response-docker), folder
`warehouse/`: agent commit `cb27139` is lab commit `6ac60dbb3f6874ac07ce03c7d19bbae5f470d985`, and
`warehouse-v1.0.0` is byte-identical to it. The manifest's `source_commit` and its
`environments/docker_demo/*` hashes describe that capture and are kept unchanged. Lab contract
version 2 doesn't change the shape of `/events`, `/health` or `/rules`, so the files stay valid
evidence. A new capture records the lab's own repository and commit as `lab_repo` and
`lab_commit`.

## Reproduce

Run these in PowerShell from the `warehouse\` folder of a bounded-response-docker clone at the
agent's pinned lab tag, with Docker Desktop running Linux containers:

```powershell
docker compose build
docker compose up -d --wait --wait-timeout 90
docker compose exec -T orders python demo.py ready
docker compose exec -T orders python demo.py reset
```

Then, from this repository's root, with `--lab-dir` naming that `warehouse\` folder:

```powershell
py -B tests\warehouse_evaluation\capture_warehouse.py --lab-dir ..\bounded-response-docker\warehouse --replace
py -B tests\warehouse_evaluation\capture_warehouse.py --lab-dir ..\bounded-response-docker\warehouse --check-credential
```

Finally, from the lab's `warehouse\` folder:

```powershell
docker compose down --volumes
```

A recapture produces new `run_id` values and timestamps. The normalized digests in the manifest
should not change. `--replace` keeps the existing `NOTES.md` files, so review them against the new
capture.

## Sharing rules

- **No runtime control credential.** Mutations ran only through the lab's trusted CLI inside the
  container, so the credential never reached the host. Before teardown, the package was compared with
  the live credential inside the container (result: `clean`). The credential volume was then deleted.
- **No lab command names, fault-hook state or expected conclusions** in this folder. An offline test,
  `tests/warehouse/test_warehouse_evidence.py`, checks this.
- **No host or laptop logs, no personal data, no host paths.** All identities and hosts are synthetic
  lab values.

## Limitations

- **Process telemetry is modeled.** `process_start` is application evidence (`detail.modeled: true`),
  not kernel tracing.
- **Timestamps are real.** Event timestamps are real UTC observation times, so they differ between
  repetitions.
- **Some reads have no timestamp.** `/health` and `/rules` carry none. `captured_at_host_utc` in the
  manifest is host-clock capture metadata, not lab evidence.
- **Small, fixed lab.** It is a single-operator lab with one fixed destination. The baseline describes
  that lab, not a production workload.
