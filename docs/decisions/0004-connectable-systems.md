# 0004: Connectable systems

**Status: accepted, 2026-11-18 (plan revision 7, section O; decisions D18–D24).** Person A
decided; D18 makes that enough for this section.

## Context

The product (agent `v2.0.0`, lab `warehouse-v3.1.0`) reached a system only through a connector, but
connecting a new Docker system still meant writing a Python connector of about fifteen modules, for
a system that already spoke a contract shaped like the warehouse lab's. The settings could name only
the warehouse, one runtime folder and one writer lease served one agent, and the core still knew some
of the lab's vocabulary. The goal for revision 7 is a portable product: an agent that attaches to
other Dockerized systems through clear connectors, in both directions: the agent reaching a system,
and a system making itself reachable.

## Decisions

**D18. Change control.** As D14: Person A approves alone, policy, contract, manifest and interface
changes included. One `connect` branch per repository, one commit per task, one pull request per
repository. The lab's pull request merges, and its releases are tagged, once the lab's checks pass;
the agent's pull request is reviewed and merged by Person A and tagged `v3.0.0`. Live checks stay
within 60 model calls, recorded in `docs/releases/v3.md`.

**D19. One agent contract, pulled.** A system serves one versioned HTTP contract,
[agent contract 1.0.0](../contracts/agent-contract-v1/README.md): `/ready`, `/capabilities`,
`/events`, `/health`, `/controls`, `/metrics`, `/operations/{id}`, and, under a separate control
identity, `POST /controls/{action}` and `POST /probes/{probe}`, idempotent on an operation ID. The
agent only pulls: nothing on the agent listens for a system. One generic contract connector
(`integrations/contract/`) serves every such system from its reviewed manifest; a hand-written Python
connector stays possible, as a plugin. Controls go over HTTP with a control token from the private
folder, or through one fixed program run with `docker compose exec`. *Why:* a contract plus data
scales to systems the agent's authors never saw; a pull model keeps the agent's attack surface where
it was. The warehouse keeps its Python connector and gains an adapter too, so the same lab runs
through both connectors and their answers can be compared.

**D20. Reviewed manifests, pinned.** A system's manifest (JSON: its actions with exact targets,
kinds and reversals, its rules from a predicate library, its counters, its comparison model, its
wording) and its reviewed reference are pinned by SHA-256 in `manifests/lock.json`, which a test
recomputes. An unpinned or edited manifest loads but observes only: no grant, human or policy.
*Why:* a manifest is policy; it gets the same review as code.

**D21. Docker runtime, read only.** For a system with little telemetry the agent may read its local
Compose project's runtime (`ps`, `inspect`, `stats`) as counters, only for a project carrying the
`bounded-response.agent: read` label, only on this computer's engine, never from a container and
never with `DOCKER_HOST` or a remote context. No container control (O11 is deferred).

**D22. One agent per system.** Each system gets its own agent: its own configuration folder,
runtime folder (`BRA_RUNTIME_DIR`) and port. The writer lease is named for the system, and a system
lock keeps a second agent for the same system on this computer out, whatever its runtime folder. The
agent runs on the host (`bra serve`) or as a locally built container attached to the system's
network by a Compose override, its dashboard on loopback and no Docker socket.

**D23. Bounded autonomy by kind.** The code allowlists an action *kind*, today one: restricting one
exact flow (`restrict_flow`). A manifest action of that kind runs without per-action approval only
when its pinned manifest and its pinned policy both list it, and every gate check of D11 runs
unchanged. *Why:* the narrowest containment, named twice by reviewed data, is the only one the agent
may take alone on a system its authors don't know.

**D24. The second system: a document portal.** A new, lean, living portal in
bounded-response-docker `portal/`: users and API keys, a file store, a partner sync to one external
destination, ambient traffic from boot, four containments with reversals (restrict one helper's flow,
revoke a key, block the destination, switch to read-only), four attacks and an operator console. It
serves the agent contract natively through the vendored `contract_kit`, so the agent connects to it
from its manifest with no Python of its own.

## Consequences

- A Python app serves the contract with `contract_kit` (its actions, probes, counters and events
  described once); any app can add the adapter template instead; `bra verify-system` checks a
  running system, `bra connect` drafts a manifest that observes only until a person reviews and
  pins it, and [connect-a-system.md](../connect-a-system.md) walks through it.
- The core gained what living systems needed: a capture neither shows nor binds the business count,
  which moves with ambient work; a manifest's unit *companions* (a process starting beside its
  denied uploads) join a containment echo; one MCP server per served system.
- The warehouse runs through both connectors with the same flags, comparison and matrix answers
  (`tests/test_warehouse_through_contract.py`), and the portal through the contract connector alone
  (`tests/test_portal.py`).
- Accepted limits: the contract has no push, so detection is as fresh as the scan; the adapter's
  journal lives in its own volume, and an adapter restart before a lookup falls back to the control
  event; Docker runtime counters are counters only, never events; container-level controls wait for
  a later decision.
