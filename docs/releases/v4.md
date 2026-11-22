# v4.0.0: attach to any system, live verification record

Section Q ([CHECKLIST.md](../../CHECKLIST.md#q-attach-to-any-system), decisions D26 and D27). This
page records the live checks of 2026-11-19 (UTC 2026-11-20) with their real outcomes, including
what went wrong and what was changed because of it. It holds identifiers and outcomes only: no
model text, traces, credentials, tokens, gateway address or personal paths. Person A set the cap
at 40 model calls; these checks used 12: 8 for the resilience runs (Q5) and 4 for the simplest
install's analysis (Q7).

## What ran

| Item | Value |
| --- | --- |
| Agent | Branch `attach` (Q1–Q4 committed, Q5's changes committed with this record) |
| Labs | `bounded-response-docker` branch `connect` at `9727b81` (lab pull request #11, not yet merged): the document portal 1.0.0 |
| Off-the-shelf app | Gitea 28.3.0 (`gitea/gitea:28.3.0`) with SQLite, from a Compose file written as its own deployment would be, in a temporary folder outside every repository; synthetic users only (an admin, `alice`, `mallory`) |
| Install | The wheel `bounded_response_agent-4.0.0-py3-none-any.whl`, built locally from the branch; pipx 1.18.19 installed for this user |
| Model | The gateway and model the private `overrides.toml` names, for Monitor and Decision (the resilience runs only) |
| Platform | Windows 11, Docker Desktop 29.7.2 (Linux containers), Compose 5.3.1, Python 3.14.7 |
| Folders | The resilience runs used the private folder and `~/.bounded-response-runtime`; every other check used a temporary configuration and runtime folder outside every repository, with no model settings |

## Install like a program (Q1)

| Check | Outcome |
| --- | --- |
| Build | The wheel builds from a copy of the tree with setuptools 84.2.1; the offline suite checks the same build for every run-time file |
| `pipx install --python 3.14 <wheel>` | `installed package bounded-response-agent 4.0.0, installed using Python 3.14.7`; `bounded-agent.exe` on the user's path |
| `bounded-agent version` | `bounded-response-agent 4.0.0`, the private folder, and the runtime folder `~/.bounded-response-runtime/default`: no clone involved |
| The installed command | `list`, `start gitea` and `check gitea --no-lab` ran from the pipx environment against the attached Gitea. The check found three problems (see [Problems found](#problems-found)), fixed on the branch |
| Upgrade | `pipx install --force --python 3.14 <wheel>` with a wheel built after the fixes. `check gitea --no-lab` then passed every check but the model settings, which that temporary folder doesn't have: the store, the port (`8002: gitea's agent runs there`) and `pinned in the local lock (reviewed by live check (scripted) on 2026-11-20)` |
| Uninstall | `pipx uninstall bounded-response-agent`: `uninstalled bounded-response-agent!`, and `bounded-agent.exe` gone from the user's path; the folders stayed |

## Attach (Q2, Q3, Q4)

**The portal, natively.** `bounded-agent attach portal-demo` found the project with `docker
compose ls`, read its configuration, and found the contract on `127.0.0.1:8775` with one `GET
/ready`. It saw the project's opt-in label for read-only container counters. Reads are open and
controls go through the portal's own program, so it made no token. All twelve checks passed, with
a warning that the run had no events yet. The manifest this build ships for the portal is pinned
in `manifests/lock.json`, and attach used it. The agent started in the background on port 8001;
`list` showed it, and `stop` stopped it gracefully.

**Gitea, through a generated adapter.** No service of `gitea-demo` answers the contract, so attach
offered an adapter, with its answers from a file:

- one log, Gitea's own output, through Docker's GELF logging driver, with three reviewed patterns
  (requests, API sign-in failures and web sign-in failures);
- the health check's URL, read from the service's own health check;
- one control, `suspend_mallory` (`disable_account`): a fixed `PATCH` to Gitea's admin API, with
  its lift and its state read. Gitea's admin token came from a file and was never printed.

It wrote the adapter and its override, and printed the `docker compose ... up -d --build`
command, which the operator ran. Gitea was recreated with GELF logging; its data volume was kept,
and `docker compose logs` kept working. Three failed sign-ins by `mallory` then arrived as three
`login` events (`denied`), with their counter (`failed_logins{user=mallory} = 3`). Every check
passed, including that the read identity refuses a read without the token. The draft was written
with one action and no probe, and the agent ran on port 8002, observing only.

**Review and local pin.** The reviewer's TODO items were filled in: the action's wording, and two
rules, G1 (a failed sign-in) and G2 (Gitea unavailable). Then `bounded-agent review gitea` walked
the five parts and pinned the files in the local lock. **This live check confirmed the parts
through `--answers`** (reviewer `live check (scripted)`); the review's own logic is the same one a
person goes through at the terminal. After a restart, `list` and the System tab said `pinned in
the local lock (reviewed by live check (scripted) on 2026-11-20)`. Three more failed sign-ins
were each flagged by G1. No dashboard was open and no model was configured in that folder, so
nothing was analyzed. The draft has no comparison, so the agent would only propose monitoring
there.

## Resilience runs (Q5)

All on the portal, from its attached folder, with `[watch] analyze_headless` on so each analysis
started by itself, and the operator's mode left at bounded autonomy (the portal's policy lets
`restrict_helper_flow` run that way). A clone-only harness, `tools/resilience.py`, ran the same
agent with one fault at its first control. Nothing in the shipped code changes for it. The attack
was the lab's own `demo.py attack rogue-upload`, after a `reset`.

| Run | What happened | Outcome |
| --- | --- | --- |
| Killed just before a dispatch | Decision proposed `restrict_helper_flow` and bounded autonomy authorized it. The journal marked `OP-852248AEB60A` dispatched, and the process ended (exit 70) before sending | On the next start the agent asked `/operations/OP-852248AEB60A` and reconciled it as `not_applied` ("the system reports it not found"). It was never sent; the portal's control stayed off. 3 model calls |
| Killed just after a dispatch | `OP-CD887F535F84` was sent and the portal applied it (`applied`). The process ended (exit 71) before the answer was recorded | On the next start it was reconciled as `applied` ("the system recorded it"), never sent again. The portal holds exactly one `control_changed` event for it. 2 model calls |
| A control's answer lost | `OP-F5F2CAB30D82` was sent and applied, and its answer was lost on the way back | The executor asked `/operations/OP-F5F2CAB30D82`, found it applied, and went on: "Exact restrict_helper_flow verified, and the mission holds". One dispatch and one `control_changed` event. 3 model calls |
| The system stopped while the agent ran | `docker compose stop portal-api` for about 40 seconds | Status `unreachable` ("The system doesn't answer"). No operation, no write and no model call. On `start`, "Document portal ready again". The portal starts a new run when its API restarts, and the agent followed it from its first event. Its cursor had reached event 9 of the old run when the API stopped |
| The network cut under a containerized agent | The agent from `attach --container`, on the portal's two networks. Both were disconnected for about 20 seconds, while the lab recorded four events | The log says "read failed (unreachable)" and "No analysis until the Document portal is ready", then "ready again" and "4 new events". The cursor resumed at the portal's latest event (8) with nothing lost. No operation was written. The dashboard itself was out of reach during the cut, since its published port runs through those networks |

The two kill runs and the lost-answer run each used bounded autonomy's budget (two per 600
seconds), so the lost-answer run waited for the window. Model calls: 3 + 2 + 3 = **8 of 40**. The
other runs and checks called no model.

## Simplest install (Q7)

Added after Q1–Q6, so that someone outside the team installs and attaches with as few steps and
decisions as possible. Checked live the same day with uv 0.13.7 and Docker Desktop 29.7.2
(Compose 5.3.1), each install from a wheel built from the branch (the repository is still private,
so the release URLs aren't reachable yet).

| Check | Outcome |
| --- | --- |
| `install.ps1 <wheel>` on Windows 11 (uv already present, so its own install step didn't run here) | `Installed 1 executable: bounded-agent`, on Python 3.14.7, and `bounded-agent version` ran from `~/.local/bin`. Run again over the installed agent, it reinstalled cleanly |
| `install.sh <wheel>` in a fresh `debian:bookworm-slim` container with no Python and no uv (curl added first) | The script installed uv 0.13.7, uv downloaded Python 3.14.10 and installed the agent; `bounded-agent setup --no-model` then passed every check, with the warning for no model. With no terminal, the script said to run setup next instead of asking. `uv tool uninstall bounded-response-agent` removed the command |
| `bounded-agent setup --no-model`, then `setup` again | The first wrote only the local lock's key and passed (`[WARN] Model settings: no model is set up`). The second offered OpenAI, another gateway or none (see problem 9) |
| An upgrade with an agent running (Windows) | After the fix (problem 10), the installer said `Stopped gitea`, installed the new wheel, and `bounded-agent start gitea` brought the agent back |
| Attach Gitea 28.3.0 with the new steps, through the installed command and the private folder | Attach ran setup first (it kept the model settings and key, and made the local lock's key). The `access` format read Gitea's own access log (`[log] logger.access.MODE = console`, Gitea's combined format) with no pattern to write. Attach printed the `docker compose ... up -d --build`, ran it on the scripted yes (`run_up`), waited for the contract and checked it. The draft held G1 (a refused HTTP request), G2 (a service unavailable), the `http_requests` counter and the wording of `suspend_mallory`; the scripted review pinned it, and the agent started |
| Three failed sign-ins by `mallory` (HTTP 401), then one by `alice` that succeeded | Three `http_request` events, `denied`, and one `allowed`; G1 flagged the three, in one incident. Query strings weren't kept |
| One analysis with the model (`[watch] analyze_headless` set for this system) | It started five seconds after the flags. Monitor assessed `needs_review` (medium confidence): repeated unauthenticated requests from one client warrant review, but don't establish intent, and Gitea stayed available. Decision proposed continued monitoring, with no control change, since the draft has no comparison; the incident closed. **3 model calls**, after a first attempt that used 1 and stopped at problem 13 |
| Cleanup | Gitea detached, its project and volumes removed, the local lock's files removed again: the private folder holds what it held before. The agent uninstalled; uv stays |

The review was confirmed through `--answers` (reviewer `live check (scripted)`), as in Q4's check.

## Problems found

Each was found live and fixed on the branch, with a test:

1. **A background agent from a clone didn't start** (`No module named bounded_agent`): it ran in
   its runtime folder, where the clone's packages aren't on the path. The agent's environment now
   names the clone when it runs from one.
2. **`start` and `list` couldn't tell which agent answered.** The dashboard's routes need its
   page's token. The dashboard now answers `GET /api/agent` with its version and system (no
   token, no secret, Host-checked), and `start`, `stop` and `list` ask it before they act on a
   process.
3. **An answers file run without a terminal stopped with `EOFError`.** A question the file doesn't
   answer now takes its default when it has one, else names the key to give.
4. **The adapter's configuration check used one stand-in secret for both identities,** which the
   kit refuses. It now uses one per identity.
5. **The fault harness first loaded the root settings.** It set the system after a module had read
   them, so the root's warehouse settings loaded, and the runtime folder's owner check refused
   them as it should (O2b). The harness now sets the system first.
6. **The container mode:**
   - it mounted an `overrides.toml` that didn't exist (Docker makes a folder of it), so a missing
     file is now never mounted;
   - it kept settings written for the host after the mode changed, so attach now refuses kept
     settings that don't fit the agent, and says why;
   - it wrote `docker_project`, which an agent in a container can't use, so that is no longer
     written for a container;
   - the dashboard refused its own published port, because its Host check expects the port it
     listens on, so the container now listens on the port it publishes;
   - its store was unavailable, because the runtime volume was root-owned and the agent isn't
     root. This predates section Q (O13d): `deploy/Dockerfile` now gives `/runtime` to the agent's
     user, so a new volume takes that owner.
7. **`bounded-agent check <system>`:**
   - it compared the store's owner with the connector's ID, where a contract system's store is
     bound to `contract/<system>`, so it now asks the connector's setup hooks;
   - it checked port 8000 instead of the system's own port, and now checks the system's port;
   - it failed the requirements check because a pipx environment has no `pip` of its own (pipx
     shares its own). The pins are still compared with the installed packages' metadata, and
     `pip check` runs only where pip is installed.

Found by Q7's checks:

9. **A closed input left half a setup.** On Windows the null device says it is a terminal, so a
   script's setup took the OpenAI default, wrote `overrides.toml` and then stopped at the key,
   leaving model settings with no key. Setup now asks everything, the key included, before it
   writes; and the asker asks Windows' console whether a person is there, so a script is never
   taken for one (and no browser opens for it).
10. **An upgrade with an agent running broke the install on Windows.** uv couldn't replace the
    environment a running agent held open, after it had already removed part of it, and
    `bounded-agent` stopped working until it was reinstalled. The installers now run
    `bounded-agent stop --all` (new) first, and the guides say to start each agent again.
11. **The adapter's own requests kept the watch from ever settling.** Gitea's access log carried
    the adapter's health polls, Docker's health check and the adapter's reads of the control's
    state, an event every few seconds, and the watch waited for a scan with no new event, so no
    analysis ever started. The `access` format now leaves out the paths the adapter calls
    itself; and the watch also counts flagged activity as settled after three scans in a row with
    no new flag, so a system whose routine traffic never stops is analyzed too (`SETTLE_SCANS`;
    a quiet system settles as before).
12. **A second adapter on other ports refused every read.** The adapter's listener checks the Host
    it is reached by against the port it listens on, 8790 inside its container; published on
    another host port (8790 was taken), every read was `403 Unexpected Host`. The adapter now
    listens on the ports it publishes, as the agent's own container does since Q5. Checked live
    with 8790 held: the contract answered on 8791.
13. **A draft could never be analyzed to the end.** With no comparison in the manifest, the
    contract connector's comparison lacked the request lists Decision reads, and Decision stopped
    as "unavailable" before calling a model. It now gives the same shape with nothing in it, and
    Decision proposes continued monitoring.
14. **Attaching a system again passed the agent's override twice.** `docker compose ls` lists a
    project with the files it was last started with, the agent's own override among them; the
    printed `up` then named it twice and Compose refused the merged file. The agent's own files
    are no longer taken for the project's, and no file is named twice.

## Attach like USB-C (Q8-Q16)

Revision 9's live checks, on 2026-11-21, with their own cap of 60 model calls (D25's note): they
used **23** (17 on the sign-in app, 6 on the auth log), including the runs that found problems 15
to 20. Each run used the release path: the wheel built from a copy of the tree, installed with
`install/install.ps1` (and reinstalled with `uv tool install --force` after each fix), attached with
`bounded-agent attach --answers` and run as a background agent with `[watch] analyze_headless`
set for the system. The lab's `signin/` and `authlog/` ran from the lab's `attach` branch.

| Check | What happened |
| --- | --- |
| Attach the sign-in app | The contract found on `127.0.0.1:8780` (1.1.0, reads open on loopback); the agent's tokens made, the printed `up` with the identities override run on the scripted yes; every system check passed (16 of 16: the 1.1.0 rules, standard events, the shipped manifest); the agent started on 8002. Found problem 15 first |
| Repeated failed sign-ins, answered automatically | 8 failed sign-ins as `dana` from `198.51.100.7`: S1 flagged; Investigation assessed `needs_review` (high confidence); Response proposed `rate_limit_logins` on `198.51.100.7`; the gate judged it automatic, bounded autonomy passed all 15 checks, and the Executor applied and verified it: the app limited the client to 3 attempts a minute. **3 model calls**, after runs that found problems 16 and 17 (4 calls) |
| The app lifts the limit itself | Five minutes later the app's own clock lifted it (`limits: {}`), with no agent step |
| A higher-impact response waits; the agent goes on | `dana` attacked from three new clients at once: Response proposed `disable_account` on `dana` (the gate: approval, "disable_account always needs your approval"), which waited on the card. `bob` then attacked from a fifth client: the waiting request moved to the inbox with its reasons, and the agent analyzed the new burst. **5 model calls**, after a run that found problem 18 (2 calls) |
| An option Response made itself | For that burst Response proposed a rate limit on the fifth client as its own option; bounded autonomy declined it ("an option the Response agent made itself needs your approval the first time") and it waited for approval (2 model calls, plus 1 for an analysis the app's own expiry made stale, honestly: a control changed under it) |
| Approving the waiting requests | Not done here: the session's permission check refuses an agent approving a control in the operator's place, rightly. The approval path is tested offline (`tests/test_inbox.py`) and is in the testing steps for a person ([docs/demo.md](https://github.com/andrewhe6/bounded-response-agent/blob/caee6209f005a18dd9ab6df415cb431c512e758d/docs/demo.md#test-the-connection)) |
| Attach the auth log | `bounded-agent attach authlog-demo`: no contract, so the adapter, its output read through GELF with the `auth` format and no admin call; the scripted review pinned the draft (the standard rule, no action) in the local lock; the agent started on 8001. Found problem 20 (cosmetic) |
| The same rule on the auth log, observed only | A burst of 8 failures from `198.51.100.8` on the host: S1 flagged "5 failed sign-ins from 198.51.100.8 within 60 seconds on bastion"; Investigation assessed `needs_review`; Response proposed continued monitoring, the only option, and the incident closed; nothing was sent. **3 model calls**, after runs that found problem 19 and an Investigation answer its existing check refused (3 calls) |
| Cleanup | Both agents stopped and detached, both labs down with their volumes, the agent uninstalled, and the private folder back to what it held (the local lock and its key, which these runs made, removed) |

Problems found, each fixed on the branch with a test:

15. **Attach gave the agent no read token for a system whose reads were open until the agent's
    identities arrived.** The sign-in app opens its reads only until the identities override
    mounts a read token; the agent's settings had been written without it and every read was
    refused. Attach now uses its read token whenever it made one (a read token sent to open reads
    is accepted).
16. **Response's capture went stale on every ambient sign-in.** Response captured the system again
    and required Investigation's digest; a fresh capture holds every event up to now. Response now
    reads the capture Investigation read, while it is still current (its events still the first,
    its health, controls and reference unchanged).
17. **The model named a listed option as its own single step**, which the strict schema's required
    `steps` invites; it is accepted as a listed option, and the schema now describes the field.
18. **A client already limited took the rate limit's option.** The option aimed at the client the
    evidence names most, which the control already held, so it wasn't eligible and the model's
    choice was refused. Held targets are now left out, and the option aims at the next one.
19. **Continued monitoring with a duration was refused**; monitoring changes nothing, so stray
    values are dropped.
20. **The review showed a standard rule as "Rule ?"**; it now shows the rule it names.

Found while building Q16 too: a repeated action ID made the store fail and switch itself off (it is
now refused calmly), approving an inbox request while another waited on the card was refused as
busy (the card's request now joins the inbox), and requests left waiting by a stopped agent stayed
"waiting" (a restarted agent marks them expired).

## One command, one confirmation, one loop (Q17-Q28)

Revision 12's live session for Q23 and Q28, on 2026-11-21 (UTC 2026-11-21 and 2026-11-22), with
its own cap of 60 model calls (D25's note for revision 12). It used **27**: 24 counted by the
sign-in agent's model ledger (bastion's counted none) and 3 the ledger missed before problems 22
and 23 were fixed. The agent ran each step (Docker Desktop, the installer, the lab's CLI); the
person (Person A) made every confirmation, approval and rejection, in their own terminal and on the
hub's page. Every run used the release path: the wheel built from a copy of the tree and installed
with `install/install.ps1`, reinstalled the same way after each fix, with `bounded-agent start
--at-login` starting the agents again. The lab's `signin/` and `authlog/` ran from its `attach`
branch (`1bd4736`).

| Step | What happened |
| --- | --- |
| Install | `install.ps1 <wheel>` installed 4.0.0 with uv; setup kept the private folder, its model settings and its key (never shown), made the local lock's key and ended `Setup OK.` |
| 1. `bounded-agent attach --yes` | With no location, it attached the two labeled projects, watching. **The sign-in app** (`contract:8780`): its reads answer with no token, so it was watched at once, with no token, no override and no restart; every system check passed, the new one too (`Protected targets: 3 declared by 2 action(s), each in its format and none held`). **The SSH host** (`logs:auth`): attached as `bastion`, named after its labeled service, through the adapter, which needed its project restarted once with the agent's override; its draft has no action. One login entry in the user's Startup folder; `status`: both enabled, bounded autonomy, watching, analyzing with no dashboard open. **The Mapper** drafted the sign-in app's map (one business function, *Signing in*, with 5 points to review) in **1 call**; for `bastion` it found no flow to name (no sign-in logged yet) and used none |
| 2. `bounded-agent review signin` | The person ran it: kept the protected targets (`127.0.0.1` and `::1` for clients, `admin` for accounts), took the five-minute limit and confirmed once. The lock entry pins the manifest, the reference, the parts and the map, as a person's review (not scripted); the policy makes `rate_limit_logins` eligible for bounded autonomy. The agent's tokens were made, the printed `up` restarted `signin-demo` with its identities on the person's yes, and the agent restarted on 8002 with the pin (bounded autonomy, policy pinned, writes allowed). The app's reads now refuse a request with no token (401) |
| 3. Failed sign-ins from `198.51.100.7` | `signin.py attack`: 8 failed sign-ins as `dana`. S1 flagged "5 failed sign-ins from 198.51.100.7 within 60 seconds"; Investigation's report was refused twice (problem 21; 2 calls, no proposal). Run again after the fix: Investigation and Response (**3 calls**) proposed `rate_limit_logins` on `198.51.100.7`, the gate judged it automatic, bounded autonomy authorized it by policy, and the Executor applied and verified it. 30 seconds later the follow-up found it **contained** (1 call, missed by the ledger: problem 22). The app lifted the limit itself later |
| 4. A proposal that waits: reject, think again, answer from `follow` | Three clients (`198.51.100.11` to `.13`), 7 failed sign-ins each as `dana`. Response's first reply planned a step at a client the evidence doesn't name, which trusted code refused (2 calls); the next analysis proposed `disable_account` on `dana` (3 calls), and the gate asked for approval ("disable_account always needs your approval"). The person rejected it with `bounded-agent reject <id> --reason "..."` ("Rejected: nothing changes."). Response thought again (1 of 2) through a fresh analysis, but its reply was refused and the rejection went unanswered (problem 23; 2 calls missed by the ledger). After the fix, with three new clients (`.14` to `.16`): the same proposal waited (3 calls) and moved to the inbox when a second burst's analysis (4 calls) proposed it again. The person rejected the first with the same reason; the re-think's reply (1 call) was refused for its comparison (problem 24), so the fixed order answered: nothing less disruptive would stop the activity, and it suggested `disable_account` once more. In `follow`, the person's approval of the inbox's request while the re-think ran was refused ("The agent is busy with another stage; approve it again in a moment."); the person then approved the re-suggested one: **Applied and verified**. Its follow-up found it contained (1 call), and after the quiet period the agent proposed its undo |
| 5. `disable`, `status`, `enable` | The person ran `bounded-agent disable signin`: it listed the disabled account as the lasting control in effect, offered its undo, showed the undo the agent had already proposed and asked for its exact approval, which the person gave: **Undone and verified**, then **Paused**. The undo's follow-up was dropped, since the agent paused. `status`: `signin  paused ... now paused`. Six failed sign-ins were made while it was paused, and nothing was scanned; `enable signin` resumed, but its first scan skipped them (problem 26). After the fix the agent paused again (nothing in effect, so nothing to undo), six failed sign-ins came from `198.51.100.41`, and `enable signin` said "Resumed at event 549: nothing was lost while the agent was paused". The agent then flagged and analyzed them: `disable_account` on `dana` waited (2 calls) |
| 6. The hub, and detach | `bounded-agent dashboard` (port 8150) listed `bastion` (watching, nothing waiting) and `signin` (waiting, 1 request). The person rejected that request from the hub's page (no reason was recorded); Response thought again (1 of 2; **2 calls**) and proposed a less disruptive `rate_limit_logins` on `198.51.100.41`. The gate judged it automatic, but bounded autonomy declined it ("it would not stop every observed suspicious flow": the capture held the earlier clients too), so it waited for a person, until a later restart ended its wait (problem 29). The person ran `bounded-agent detach bastion`: it stopped the agent and removed its settings, then stopped with a traceback, since the hub held its runtime store open (problem 27). With the hub stopped and the fix installed, the runtime folder was removed. `list` then showed only `signin`, and the login entry stayed while its agent wants it |
| Left running | `signin` attached, its agent running and starting at login; both lab projects up. `authlog-demo` still runs with the adapter's override: detach stopped before printing the command that starts it without (`docker compose -p authlog-demo -f <its compose.yaml> up -d --remove-orphans`) |

Problems found, each fixed on the branch with a test:

21. **Investigation's report was refused by its own rule** (`6aaa209`). The model assessed
    `needs_review` with `response_review` false, twice, and the validator refused both, rightly, so
    no proposal came. Neither the drafted nor the shipped instructions stated the rule: every
    system's instructions now end with the report's rules, the schema describes `response_review`,
    and such a report gets one correction round.
22. **A follow-up was logged as a manual analysis, and its call went uncounted** (`ae68da3`). It is
    now the watch's own analysis, and its calls reach the model ledger.
23. **A re-think could leave a rejection unanswered** (`53edeaf`). Told the rejected option was out,
    the model left it out of its alternatives too, and the validator refused the reply. The capture
    had moved on, so the re-think ran through a fresh analysis, which never answered the rejection
    when it ended with no proposal, and its calls went uncounted. A re-think may now leave the
    rejected actions out of its comparison, a fresh one that gives nothing says so and stands the
    agent down, and its calls are counted.
24. **A re-thought reply that skipped an alternative was refused outright** (`194c902`); it now gets
    one correction round naming the actions to compare. In the same commit: `disable` and `detach`
    offer the undo the agent already proposed, instead of asking for a second one that would be
    refused.
25. **An upgrade with agents running broke the install** ("Access is denied", twice; `2501ee5`,
    `c356cfa`). `stop` returned once an agent's port closed, a moment before its process ended and
    released the program's files. It now waits for the process, and both installers try once more
    after five seconds, then say what to do.
26. **What happened during a pause was skipped on resume** (`c86a6eb`) when an undo had run just
    before the pause: the skip of the Executor's own probe events covered them. Events after the
    pause are now always read.
27. **The hub held a detached system's store open** (`5425e5f`). Reading whether an agent is paused
    never closed its connection, and Windows keeps an open file locked, so `detach` stopped with a
    traceback. The connection is closed, and detach removes what it can, finishes the rest and says
    what is left.
28. **A rejection's reason stayed on the request once it was approved** (`2c67c1a`): a reason now
    belongs only to the answer that gave it.
29. **A request bounded autonomy declined stayed `automatic` in the store** (`138e30a`), though it waited for a
    person, and after a restart ended its wait. It is now saved as waiting for approval, and a restart
    expires a waiting request on the card as it does one in the inbox.

Seen and left as they are: Response's own re-think was refused both times in step 4, so the fixed
order answered there, and its re-thought proposal came in step 6; trusted code refused a plan step
at a client the evidence doesn't name, as it should; and the drafted actions' labels keep the
system's trailing period ("disable one demo account."), which reads oddly in the log.

## Install, tightened (after Q17-Q28)

The session's nine reinstalls showed where installing was still awkward: every upgrade left the
agents stopped, installing from a clone needed a wheel built by hand, and a new terminal was often
needed. The installers were changed (Q7h) and checked on 2026-11-21 on this computer, with no model
call, from the branch's working tree:

| Check | What happened |
| --- | --- |
| Upgrade from the clone, over the previous build | `install.ps1` with no argument built the clone with uv into a temporary folder and installed it. The previous build's `stop --all` remembers nothing, so `start --again` said "No agent to start again." and `signin` stayed stopped (started by hand): the one upgrade that comes from a build before this change |
| Upgrade from the clone, with the agent running | `Stopped signin; bounded-agent start --again starts them again.`, the build, `Installed 1 executable`, then `Started signin again: http://127.0.0.1:8002`; `status` showed it watching. No temporary build folder was left |
| `irm \| iex` | The script piped to `iex` in a PowerShell session (the wheel through `BRA_WHEEL`, since there is no release yet): it upgraded, started `signin` again, and the same session found `bounded-agent` with no new terminal |
| Setup's offer, with no terminal | `bounded-agent setup --offer-attach --no-model` with a temporary configuration folder, while two Compose projects ran: no question, `Setup OK.` and the next step |

Not checked live: the offer itself at a terminal (the session can't answer a prompt; the test
answers it), and the full-path hint, since this computer's PATH already holds uv's folder.

## Not done here

- Someone outside the team installing from the release and attaching to another team's lab and an
  off-the-shelf app, following only the guides (Q's first done-when box). The guides are written
  for that person; the run is theirs to do.
- Approving a request live (Q16) was left to a person; the person did it in the Q17-Q28 session
  (steps 4 and 5).
- The release itself: the tag `v4.0.0`, with its wheel and the two installers as assets, once the
  pull request merges. The one-line commands reach them only once the repository is public.
- The installers on macOS (no Mac here), and `install.ps1`'s own uv install (this computer had uv
  already; `install.sh`'s ran in the Linux container).
- A comparison drafted for a system: the reviewer still writes it, so a draft's agent proposes
  only continued monitoring until then.
