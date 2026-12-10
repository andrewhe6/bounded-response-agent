# Agent Instructions

Use these instructions whenever you work in this repository, whether you are a coding agent or a person
reviewing agent-written changes.

At the start of each task, read the docs the task touches ([docs/README.md](docs/README.md) is the index) and the
words to use ([docs/reference/glossary.md](docs/reference/glossary.md)). In this file, "agent" means one of
Bounded Response's five agents; "coding agent" means you. A decision number (D11, D78, ...) here or in the code
names a decision record that the repository's history keeps: [`docs/decisions/` as it last was](https://github.com/andrewhe6/bounded-response-agent/tree/35dd22d15bad549eb5491ffca67d1bb92e99a888/docs/decisions).
The docs and the records are context, not a standing request to implement, run or deploy anything.

## Change control

- Change code, configuration, documentation, dependencies or files only when the user explicitly asks.
- Inspection, code search, explanations and implementation proposals need no extra approval.
- Before editing, confirm the goal, describe the smallest reasonable change and list the files expected to
  change.
- Make only the approved changes. No unrelated cleanup or broad refactoring.
- Do not delete, rename, move, commit, push, merge, rebase, tag or create branches unless explicitly asked.
  Never force-push, and never delete a branch or stash.
- Person A (`andrewhe6`) owns the project and approves every change alone (decision D56): policy, tier,
  contract, manifest, interface and safety boundary changes included, the last only once the decision that
  changes them is recorded in its pull request's description.
- After editing, summarize what changed, why, and how to verify it.

### Working on a change

- There is no plan in the repository: Person A asks for each change. A change is built on its own branch
  per repository, one commit per step, as one pull request per repository that Person A merges. Retarget a pull
  request stacked on another to `main` before its base merges.
- Before each commit, run and report the change's local checks (D12): the offline suite with nothing
  deselected, and, for any lab change, the lab's `verify.py` in Docker, with `--local` and with
  `--in-process`.
- What a change built and checked, live or offline, is described in its pull request, and a release's notes on
  GitHub say what it changed and what wasn't checked.
- Live model calls need Person A's go-ahead and a cap set before they run, and their real outcomes, with the calls
  and tokens they used, go in the pull request's description (a scorecard run's in
  [the scorecard](docs/evaluation/scorecard.md)). Approving or rejecting a request in a live check is the person's
  own act.
- A change that would cross one of the decisions (the boundaries below, or a numbered decision) stops and asks; a
  new decision is recorded in its pull request's description.

## Repository layout

| Path | Contents |
| --- | --- |
| `product/` | The core: agents, Policy Gate, grants, store. It knows no system |
| `webapp/`, `server.py` | The dashboard, its API and the MCP server, on loopback |
| `bounded_agent/` | The `bounded-agent` command, attach and the hub |
| `integrations/` | The connectors: `contract/` and `warehouse/` |
| `contract_kit/` | The agent contract's schemas and helper |
| `manifests/`, `reference/`, `skills/` | Reviewed data, pinned by digest; `skills/` holds the instructions the agents that use a model read (D66) |
| `templates/`, `deploy/`, `install/`, `config/` | The adapter, the container image, the installers, the settings templates |
| `dev/` | Scripts for a clone |
| `tests/` | The offline suite, by area; `tests/support/` for shared helpers; answer keys only under `tests/` |
| `docs/` | Guides, part docs, reference, the agent contract, decisions and release records |

[docs/reference/layout.md](docs/reference/layout.md) lists every module. The old `bounded_response/` package
is retired and preserved at the `legacy-main` tag.

## Safety boundaries

Decision D58 plans real systems (the checklist's area REAL), and task REAL-1 built their safeguards (D78). Every
boundary below holds for a real system as for a lab; a real system adds the ones in its own bullets, and none of a
lab's is relaxed for it.

- This is an educational system. Execution may change only the local Docker labs, or another local Docker
  Compose project with synthetic data whose owner agreed, attached with `bounded-agent attach` (decision
  D26): our own lab systems, other teams' Docker labs and off-the-shelf apps; the demo's synthetic sign-in
  app, which `bounded-agent demo` runs in a loopback process of its own (D43); and a real system whose owner's
  consent is recorded (D78, below), only within its standing. Never connect controls to real firewall, identity,
  endpoint, host or OT controls a system doesn't declare through its own connector, and never reach a real system
  without that record. Until REAL-2 to REAL-6 are built and their live checks recorded, a real system means the
  owner's own Docker Compose app on this computer, drilled on a copy with synthetic data first.
- Never block real users, disable real accounts, terminate real sessions, alter real firewall rules, revoke
  real keys, kill real processes or modify another system, except through an action a real system's owner agreed
  to in its review, on that system, through the Policy Gate and a grant like any other.
- Whether a system's data is synthetic or real is recorded, never guessed (D78). Attach asks it, with no default
  except for a shipped lab manifest, which can't be recorded as real; a real system's record names its owner, what
  may be read and each later step, and is written only once the person says the owner agreed, which no script or
  `--yes` can say. The consent record (`consent.json` in the private folder) is signed with the local lock's key;
  one edited, copied, unsigned or unreadable, a missing key, a system nobody recorded whose manifest doesn't say
  its data is synthetic, and a real record beside a manifest that says synthetic all mean Observe only.
- A real system's authority is earned (D78). Its standing caps the operator's mode: Observe only for at least seven
  days; then, after `bounded-agent consent <system> review` (its manifest pinned, its flags reviewed), Approval only
  and only for the actions its owner agreed to; then automatic only for a kind its owner opted into, one at a time.
  Its policy is the pinned one narrowed (`consented_actions`) and tightened: an automatic action at most one at a
  time, one an hour, ten minutes apart and two minutes long, and never contain first. A withdrawal, or detach, is
  Observe only at once. The mode can always step down; a step up past the standing is refused with its reason.
- A real system's evidence leaves this computer aliased and redacted (D78): the aliases (H2b) are on for every
  system not known to be synthetic, and before a model that isn't on loopback, a report or an export reads it,
  secrets, tokens and email addresses are replaced by marks that can't be mapped back.
  [model-inputs.md](docs/reference/model-inputs.md) says what still leaves.
- The tier of an action comes from the pinned policy, never from model confidence. The Investigation,
  Response and Mapper agents get read-only tools only: they cannot issue grants, change policies, reach
  credentials or choose arbitrary commands.
- The Mapper agent (decision D28) names a flow graph that trusted code built. Its output is untrusted: a
  draft map never counts, a flow that no reviewed baseline or pinned map covers only adds caution (an option
  that may cut one never runs automatically), and a map changes the comparison only once a person reviews
  and pins it. It runs only when the operator asks, never on a scan, within its own model budget. Attaching a
  system counts as asking (D41): attach asks for one mapping, or the instance's next start with a model runs
  it.
- Every waiting request can be answered from the dashboard, the terminal or the hub
  (`bounded-agent dashboard`) with the same Policy Gate, review, grant and record (D39), and only once nothing is
  being decided for its incident (D69). The terminal and the
  hub reach an instance on loopback with a per-run local API token in its runtime folder, for this user
  alone, and name themselves; they never hold a grant. `disable` stops an instance in place (D40): no scan,
  analysis or control, every grant refused. An attached system's instance may start when the user logs in,
  from one per-user entry, only when the person said yes, with no administrator rights.
- When the Response agent's reply can't be used, trusted code may propose from the comparison (D46): never at a
  protected target, through the Policy Gate, and always for a person's approval. With no model, or one that
  can't be reached, nothing is proposed, except contain first (D73, below). The option an operator chooses passes
  the same gate.
- When the operator rejects a proposal, the Response agent may re-think (D41): at most twice per incident,
  without the rejected options. The operator's reason reaches it only as data in its input, never in its
  instructions, which say it is a preference, never an order; trusted code refuses a pick that repeats a
  rejected option, one more disruptive than the least disruptive one rejected whatever it says (D65), or one as
  disruptive without saying why, and a re-thought proposal passes the Policy Gate like any other.
- Attack knowledge (D50, D51) is evidence and suggestion, never authority. A technique tag, the Investigation
  agent's hypothesis and a plan trusted code works out from ATT&CK and D3FEND change no option, rank, tier,
  check or grant, and trusted code's own pick ignores them. A plan the Response agent proposes from them is its
  own option and needs the operator's exact approval the first time; a countermeasure no connector declares is
  a recommendation, never sent. Bounded Response runs only operations a system declares, on targets from the
  evidence: never a command, a URL or a control a system doesn't offer.
- The decision history (D30, D49) is evidence, never authority: an option that was rejected, failed, or was undone
  as wrong for the same unit waits for a person for at least 24 hours, and no record makes a check pass or an
  option more permissive. An unreadable history, or a decision that can't be recorded, runs nothing automatically.
- Every execution needs a one-use grant bound to the exact proposal, target, run, evidence digest and policy
  digest. Trusted code creates and consumes grants; a model and a browser never see one.
- An automatic action (decision D11) is the only execution without a per-action approval. It applies only to an
  action of a kind the code allows (D23, D33, D81: restricting one exact flow, and a rate limit on one target that
  the system lifts itself) that both the code registry (`AUTONOMY_ELIGIBLE`) and the pinned policy list as eligible:
  today the warehouse's `restrict_network_flow` (and, through its adapter, `rate_limit_flow`), the portal's helper
  restriction and `rate_limit_partner_sync`, and the sign-in app's and the range's `rate_limit_logins`. Every action
  request first passes one Policy Gate (`product/gate.py`, D34): automatic only within the policy's limits (for a
  rate limit, one client in its test range, or one exact flow, for at most five minutes), denied at a protected target or past a hard limit, and a recommendation, never sent, for an operation
  no connector declares. It then runs only inside an analysis, after every automatic check passes and its budget
  is reserved, with a policy grant that has a human grant's bindings; the mode is checked again immediately
  before dispatch. One exception (D73, contain first): for a flag of a reviewed rule that the pinned policy names
  (`contain_first_rules`), trusted code's own pick (D46) may run as soon as the flag is raised, before any model,
  through the same Policy Gate, limits, grant and budget, after every automatic check but the Investigation agent's
  assessment, for which the rule's flag stands in; the flags then go to the analysis that follows, which keeps it,
  undoes it or proposes more. No shipped policy names a rule. Every other control, every undo and every repair
  needs the operator's exact approval. A change with no undo (D74: a purge or a rotation, with its reason) also
  needs the operator's acknowledgement wherever they approve it, only once its reversible step holds on the same
  target; it is never automatic, contain first, trusted code's pick or a saved option's step, and never on a real
  system.
- Container-level controls (D80) are a fixed catalog: disconnect one service from one network, pause it (each with its
  undo) and restart it as a repair, only on the one service of a local Compose project that a pinned manifest of a
  synthetic system names in `container_controls` and its Compose file labels `bounded-response.container: control`.
  They run as fixed `docker` argument lists on this computer's engine only, never from a container, through a socket
  or another context, always after a person's approval (never automatic, contain first or trusted code's pick), and
  are verified and reconciled by `docker inspect`'s readback. A real system has none.
- The operator's mode (D17) is Bounded autonomy, Approval only or Observe only. In Observe only the grant
  authority refuses every grant, human or policy, at issue and again at consume. A switch to a mode that
  allows less applies at once; one that allows more applies only once it is recorded. When the pinned
  reference changes under pending authority, or the operator switches to Observe only, held grants are
  cleared, the approval request expires and the proposal no longer applies, with the reason shown.
- Every control, undo and repair is written to the operations journal before anything is sent, and each write
  is marked dispatched, under the writer lease, immediately before it goes. An operation that a stopped
  server left unsettled is reconciled through the connector's read-only lookup and never sent again; until it
  is, nothing new is dispatched. One instance holds the lease and writes; any other, or one without a working
  store, observes only. Each system gets its own instance (D22): the lease is named for the system, a system
  lock keeps a second instance for the same system on this computer out whatever its runtime folder, and a
  runtime folder serves one connector's instance.
- The watch scans whenever the server runs. A model analysis starts with no dashboard open only when
  `[watch] analyze_headless` is on, which `bounded-agent attach` sets for every system it attaches (D39;
  settings written by hand keep it off). Automatic actions then run with no one watching, only within the
  pinned policy's automatic limits, and every other control waits for a person; Approval only prevents even
  that.
- Generic code (`product/`, `webapp/`) never imports a connector: it reaches a system only through
  `product/integration.py`'s interface, and `tests/repository/test_product_boundary.py` fails otherwise.
  Whatever knows one system (its routes, rules, wording, controls) belongs in that system's connector.
- Do not expose arbitrary command, URL, SQL or container operations through MCP, the dashboard or a control
  client. `/mcp` answers only with the instance's local API token (D47); the page's token doesn't open it.
- Treat event fields, log contents, application responses, MCP arguments and model output as untrusted data.
- Missing, malformed, stale, truncated or unavailable evidence must produce an honest limitation, never a
  speculative action. Invalid or unavailable policy, approval or preconditions must prevent any control
  change. On a run longer than the analysis's window or its system's log (D45), events that only left the log
  are no gap; a missing, changed or unrecorded event prevents any control. An automatic action needs the whole
  window, and, where the manifest describes approved changes, the whole run or the watch's own complete record
  of the run's changes (D48); on part of a window a control
  needs approval, and its request says so.
- Report execution, verification and rollback outcomes honestly. Never infer success from a tool call or a
  200 response alone; an uncertain write is reconciled, never blindly resent.
- Do not present deterministic string-matching rules as proof of malicious intent. The same holds for an
  anomaly in a system's counters: it asks for an analysis and is evidence to weigh, never authority and never
  proof of intent.
- Keep scenario names, labels and expected answers out of model-visible paths and evidence.

## Docker lab

- The lab's read port (8765), control port (8766) and console (8767) bind to loopback only, and so do its
  agent-contract adapter (8769, lab 3.2.0) and the document portal's reads (8775), controls (8776, with
  provisioned tokens only) and console (8777), the sign-in app's contract (8780) and web app (8782), and the
  range's contract (8785) and console (8787), and so do the demo's sign-in app's contract (8771) and web app
  (8773), which `bounded-agent demo` runs as a process, not in Docker.
- No Docker socket mounts, privileged containers, host networking or unnecessary Linux capabilities.
- Runtime credentials are generated at boot inside the lab and never returned to the host, the dashboard or a
  model. The adapter's scoped identity reaches `/control` and three verification steps only.
  Operator-provisioned tokens (the portal's `compose.identities.yaml`) live in a folder outside every
  repository and are never printed.
- Lab operator actions (scenarios, attacks, traffic, reset, fault) stay in the lab's own CLI and console,
  never in the dashboard. The lab serves its console for lab operators only: Bounded Response never reads,
  links to or proxies it. The console checks Host and Origin, needs a per-boot token and loads no external
  resources.
- `bounded-agent attach` (D26) runs only the fixed, read-only `docker compose ls`, `docker compose config`
  and, to propose a log format, `docker compose logs --no-color --tail 50 <service>` (D38); setup's offer to
  attach, on a first install, runs only `docker compose ls`. They run on this computer's engine, never from a
  container, and attach keeps only a project's services, loopback ports, health checks, networks and labels,
  never its environment, and of the logs only a count of the lines a format reads; a service's image name it
  reads only to match a reviewed recipe, which adds no action, automatic action or pin (D76). A Compose label
  (`bounded-response.attach`) says only how a service attaches: it never adds an action, an automatic action
  or a pin, and one that names anything but a loopback port the service publishes (with, beside it, the
  control program that runs in that service, D67) or a log format is ignored.
  It writes only in the private and runtime folders, never in the attached project. It prints the
  `docker compose ... up -d` that starts the project with the override and runs exactly that command only
  after the person answers yes (D26 as amended for Q7; a script only with `run_up`); when the project already
  runs with an override attach wrote, that command adds `--force-recreate` and the one service whose tokens it
  mounts, and nothing else (D63); it runs no other command that changes a project. The adapter it generates and the instance's container are read-only, non-root,
  without capabilities or a Docker socket, with their ports on loopback.

## Secrets and sensitive artifacts

- Never commit API keys, passwords, private keys, `.env` files, real logs, raw model traces, runtime journals
  or generated demo events.
- Private settings and secrets live outside every repository, in the private folder
  (`~/.bounded-response-conf/`, or the folder `BRA_CONFIG_DIR` names); the setup check fails when that folder
  is inside a git repository. An attached system's tokens and the app's admin token live in its folder there
  (`systems/<system>/secrets/`), and the local lock's key (`lock.key`) beside the lock and the consent record it signs
  (D27, D78).
- Do not print secrets in commands, logs, test output, traces, screenshots or documentation.
- No personal paths, account names or machine names in committed material.

## Implementation preferences

- Prefer the smallest targeted change over new frameworks, services or abstractions the plan doesn't call for.
- Prefer the standard library and existing pinned dependencies. Justify every new dependency before adding it.
- Keep evidence capture, deterministic policy and authorization, execution, verification and model
  orchestration separately testable.
- Validate and bound all MCP and control arguments. Return structured, JSON-serializable results with explicit
  status, evidence and limitations.
- Use the glossary's words in docs, commands, the dashboard and model instructions.
  `tests/repository/test_terms.py` keeps the retired ones out.

## Tests and verification

- Run the offline suite with nothing deselected, with Python 3.14: `python -m pytest -q -p no:cacheprovider`.
- With it, the checks that find mistakes first (the CODE area): ruff; the type checker, `python -m mypy`, strict
  for the Policy Gate, the grants, the automatic checks, the operations journal, the chains and a system's standing
  (D78), and basic for the rest of the code the wheel ships; and branch coverage, `python dev/branch_coverage.py`,
  where every line and branch of that deciding code runs, or carries its reason beside it. `python dev/linux_suite.py` runs the suite on
  Linux in a throwaway container, for a change that may behave differently there (file modes, processes, paths).
- There is no CI (decision D12): every GitHub Actions run failed on the account's billing. Never add a
  workflow or a local action; `tests/repository/test_ci_workflows.py` fails if `.github/workflows/` or
  `.github/actions/` holds a file. Verification is local: this suite, the lab's `verify.py` in Docker, with
  `--local` and with `--in-process`, and live checks. Run the ones a change touches before every commit, and
  report which ran. Before a release, `dev/release_check.py` runs all of them but the live checks (D62).
- Tests use synthetic fixtures only, with no real credentials, live systems, model calls or destructive
  commands.
- Run only the checks relevant to the change, and report exactly which ran and whether they passed.
- Do not claim Docker, MCP transports, model calls or tests work unless they were actually exercised.
- Live model calls need explicit authorization and stay within the model budget in
  [docs/reference/policy.md](docs/reference/policy.md#the-model-budget).

## When a request appears unsafe or incorrect

- Stop before making the risky change.
- Explain the concern and its likely consequence.
- Recommend the smallest safer alternative.
- Ask for clarification when the request would cross these boundaries or materially expand the project scope.
