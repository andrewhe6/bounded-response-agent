# 0001: Repositories, ownership, and contract releases (P0.2)

Date: 2026-11-09 (Pacific/Honolulu).

**Status: ready for Person B's review.** Person B drafted this record. Person A
added positions and amendments on 2026-11-09; they are marked **A**. Merging it
records both people's agreement to every row. Branch protection is intentionally
not configured; see the review rule. The proposal is reference material and does
not authorize repository creation, Git operations, settings changes, or later
tasks. Only this document and [the baseline](https://github.com/andrewhe6/bounded-response-agent/blob/caee6209f005a18dd9ab6df415cb431c512e758d/docs/baseline/2026-11-baseline.md)
are in scope.

## People and authority

| Role | Lane | GitHub account | Status |
| --- | --- | --- | --- |
| Person A | Application and runtime | `andrewhe6` | Confirmed by Person A, 2026-11-09 |
| Person B | Core and evaluation | `rainemendoza` | Role confirmed by Person B; account verified with authenticated `GET /user` on Person B's laptop. Person B confirms the account by approving this document. |

Both people choose upstream `andrewhe6/bounded-response-agent` as the agent repo
and the P1.1 target. Person B proposed the app repos under `rainemendoza`.
**A:** Person A amended both to `andrewhe6`, the proposal's default of the agent
repo's owner. Person A is also the primary owner of both app lanes, and a single
owner keeps settings and any later plan upgrade in one account. Person B accepted
the other proposal defaults for the app repos: private visibility, MIT, vendored
contracts, semantic tags, app-owned management networks, and external secrets.
Person A accepts them too.

## Read-only repository verification

Verified on 2026-11-09 using `git remote -v`, `git ls-remote`, local Git objects,
and authenticated GitHub REST GET requests. No credentials were printed or
written to these documents. Initial unauthenticated 404s did not establish
visibility or absence; the results below use authenticated checks.

Person B's credential (`rainemendoza`):

| Item | `origin`: rainemendoza/bounded-response-agent | `upstream`: andrewhe6/bounded-response-agent |
| --- | --- | --- |
| Visibility / default branch | Private / `main` | Private / `main` |
| Relationship | Fork of upstream | Parent repo, not a fork |
| Live `main` tip | `3a25884fbe2ac1cd2f415109b8ac97ae1666e1b4` | `f15ef336693febf8b5109d211603ad6ea492f9c5` |
| GitHub license metadata | MIT | MIT |
| Current account access | Admin, maintain, push, pull | Push and pull; not admin or maintain |
| Collaborator access | `rainemendoza` admin; `andrewhe6` write | `andrewhe6` admin; `rainemendoza` write |
| `main` branch API `protected` | `false` | `false` |
| Protection / effective-rules details | Both endpoints returned 403, requiring Pro or public visibility | Protection endpoint returned 404; effective-rules endpoint returned 403, requiring Pro or public visibility |
| CODEOWNERS on `main` | `.github/CODEOWNERS`, root `CODEOWNERS`, and `docs/CODEOWNERS` all returned 404 | Same three paths returned 404 |
| Actions settings | Enabled; all actions allowed; SHA pinning not required globally | Settings endpoints returned 404; configuration unverified with this credential |
| Default workflow permissions | Read; workflows cannot approve PR reviews | Unverified |
| Merge methods | Merge commits, squash, and rebase enabled | Merge commits, squash, and rebase enabled |

Person A's credential (`andrewhe6`, upstream administrator) filled the gaps:

| Item | Result |
| --- | --- |
| Upstream Actions settings | Enabled; all actions allowed; SHA pinning not required |
| Upstream default workflow permissions | Read; workflows cannot approve PR reviews |
| Upstream protection and rulesets | Both endpoints returned 403: "Upgrade to GitHub Pro or make this repository public to enable this feature." `main` reports `protected: false` |
| Upstream workflows | "Offline checks" (`.github/workflows/ci.yml`), active |
| Latest CI on upstream `main` | `f15ef33`, 2026-10-30 UTC: failed in the test step of the windows-latest / Python 3.12 job; the other three jobs passed. The previous run, on `1bf40d6`, passed. |
| Earlier merge attempt | Upstream PR #3, `rainem-bigChanges` (at `cb27139`) into `main`: reported as conflicting and closed on 2026-11-03 |
| Fork access | `andrewhe6` has push but not admin on `rainemendoza/bounded-response-agent` |
| App repo names | `andrewhe6/warehouse-lab` and `andrewhe6/orders-platform` returned 404 to their owner's `repo`-scoped credential, so neither existed yet. The warehouse repo was later renamed; see the 2026-11-10 amendment below |

GitHub's protection API reported: "Upgrade to GitHub Pro or make this repository
public to enable this feature." Protection is **not set** according to the
branch API. Do not describe the 404/403 responses as successful configuration.
No billing or visibility change is authorized here. **A:** Person A decided not
to pursue enforceable protection for now; see the decisions table and the review
rule.

Authenticated metadata queries for `rainemendoza/warehouse-lab` and
`rainemendoza/orders-platform` returned 404. They were not visible to this
credential; this is not proof that the names are globally available. No repos
were created. The local working branch lacks LICENSE, CI, and CODEOWNERS.
`git show main:LICENSE` verified the historical MIT text, copyright 2026 Andrew
He; preserve the existing notice when LICENSE is restored in a later task.
GitHub metadata alone does not restore a license file to the working tree.

## Amendment, 2026-11-10: warehouse repo name

**A:** Person A renamed the warehouse repository from `warehouse-lab` to
`bounded-response-docker`. Every reference to the warehouse lab repository in
this record, the warehouse v1 contract, [CHECKLIST.md](https://github.com/andrewhe6/bounded-response-agent/blob/b35d2a705d98d3aac5260431ddcf1127fb929958/CHECKLIST.md) and
later work uses the new name. Earlier rows that record read-only queries keep the
name that was actually queried. A read-only `GET` on 2026-11-10 with Person A's
credential found `andrewhe6/bounded-response-docker`: private, default branch
`main`, one initial README commit, no license, and `andrewhe6` as the only
collaborator. Person B confirms this amendment by approving the P1.1 pull request.

## Amendment, 2026-11-10: CI without billing

*Superseded 2026-11-15 by decision D12 in [CHECKLIST.md](https://github.com/andrewhe6/bounded-response-agent/blob/b35d2a705d98d3aac5260431ddcf1127fb929958/CHECKLIST.md):
neither repository has CI any more, Actions is disabled in both, and every check
runs locally. The CI rows and steps below are history.*

**A:** No CI in any of the three repositories may involve billing. Every
workflow job runs only on a self-hosted runner (`runs-on: [self-hosted,
bounded-response]`), never on a GitHub-hosted runner. On private repositories,
GitHub-hosted runners draw metered minutes. An offline test,
`tests/test_ci_workflows.py`, rejects any job that could run on one. GitHub
Actions stays enabled so that the self-hosted runner can work; personal accounts
have no setting that blocks only hosted runners. The first runner is on Person
A's laptop (its runner doc was removed with CI). This replaces the
Ubuntu-plus-Windows hosted matrix in the agent CI row below and in the plan's lab
and orders CI steps. Linux coverage now comes from the lab's Docker checks, not
a hosted Ubuntu job. On 2026-11-10, every GitHub-hosted run in the agent repo
ended in `startup_failure`, including the unchanged legacy workflow. Person B
confirms this amendment by approving the P1.1 pull request.

## Amendment, 2026-11-10: two repositories

**A:** Person A reduced the plan from three repositories to two. The agent stays
in `andrewhe6/bounded-response-agent`. Both applications live in
`andrewhe6/bounded-response-docker`, one folder each: `warehouse/` holds the
warehouse lab, split out of `environments/docker_demo` in P1.2, and `orders/`
holds the orders platform, started in P1.4. `andrewhe6/orders-platform` is not
created. This replaces decision D2 and changes the rows marked "two
repositories" in the decisions table below. Its pull request was merged before
Person B's review, so Person B confirms this amendment afterwards, with a review
comment on that pull request or a dated note in this record.

**Why.** The boundary the plan needs is between the agent and the applications:
the agent uses each app only through a pinned contract and configuration, and no
code is imported across repositories. A third repository would add a repo, its
settings and a second app runner (runners on a personal account serve one
repository each) without strengthening that boundary. Sharing a repository costs
app-prefixed tags, path-filtered CI and two dependency styles side by side; the
rules below keep those apart.

| Topic | Rule for bounded-response-docker |
| --- | --- |
| Layout | The root holds only `README.md` (an index of the apps), `LICENSE`, `.gitignore`, `.gitattributes`, `CI_SETUP.md`, `tests/` (the billing guard) and `.github/workflows/`. Everything else belongs to one app folder. |
| Isolation | The two app folders share no code. Each has its own Compose project, image, contract, `CHANGELOG.md`, tags and path-filtered CI workflow, so either app can later move to its own repository with `git subtree split`. |
| Host ports | Never overlap. The warehouse lab uses 8765 and 8766, the agent's dashboard uses 8000, and the orders platform picks others in P3.5. |
| Tags | `<app>-vMAJOR.MINOR.PATCH`: `warehouse-v1.0.0`, `warehouse-v1.0.1`, `warehouse-v1.1.0`, `orders-v1.0.0`. Breaking API changes still bump MAJOR. |
| Contracts | `warehouse/contract/` and `orders/contract/`. JSON Schema IDs are `urn:bounded-response-docker:<app>:v1:*`. The agent still vendors each under `integrations/<app>/contract/`. |
| Pinning | `SOURCE.json` also records the app's folder in the repository (`path`), and its tag is the app-prefixed tag. |
| CI | One self-hosted runner for the repository, with the `bounded-response` label. `repo.yml` runs the billing guard on every push; `warehouse.yml` and `orders.yml` run only when their folder changes. |
| Secrets and networks | Unchanged: one folder per app under `~/.bounded-response-conf/secrets/`, and each app's own fixed management network. |

The P1.2 extraction keeps its history. The lab's files joined the repository's
initial commit at the root (lab commit `6ac60db`, merge `1d652f3`), and then move
into `warehouse/` as renames. Earlier rows and amendments in this record stay as
written. The two app drafts under "CODEOWNERS drafts" would become one file for
bounded-response-docker, with each path prefixed by `/warehouse/` or `/orders/`.

## Decisions and agreement state

Rows marked **A** are Person A's amendments, or Person A's decisions on questions
Person B left open. All other rows are Person B's positions, which Person A
accepted on 2026-11-09.

| Decision | Position | Notes |
| --- | --- | --- |
| Agent repo | `andrewhe6/bounded-response-agent` (upstream) for P1.1 | Nothing to reconcile: Person B's local `main` is only behind upstream; see the baseline review |
| Warehouse repo | **A (amended 2026-11-10):** `andrewhe6/bounded-response-docker`, replacing the earlier name `warehouse-lab` (Person B proposed `rainemendoza/warehouse-lab`) | Exists since 2026-11-09: private, `main` holds only an initial README commit. Person B needs write access. P1.2 must account for that existing commit when it pushes the extracted history. **Two repositories (2026-11-10):** it holds both apps, the lab in `warehouse/` |
| Orders repo | **A (amended 2026-11-10, two repositories):** the `orders/` folder of `andrewhe6/bounded-response-docker`; `orders-platform` is not created. Earlier: **A:** `andrewhe6/orders-platform` (Person B proposed `rainemendoza/orders-platform`) | See the two-repositories amendment |
| App visibility | Private, matching the agent repo | No visibility change now |
| License | MIT for both apps; retain applicable existing notices | Notices for the extracted lab are settled in P1.2 |
| Contracts | App-owned `contract/`; vendored in the agent under `integrations/<app>/contract/`. **Two repositories (2026-11-10):** `<app>/contract/`, with schema IDs `urn:bounded-response-docker:<app>:v1:*` | Implemented in later packages |
| Pinning | `SOURCE.json`: source repo URL, release tag, exact commit, per-file SHA-256; drift test and explicit sync script; fixtures pinned the same way, including the test-only lab `service.py`. **Two repositories (2026-11-10):** plus the app's folder (`path`) | |
| Release tags | **Two repositories (2026-11-10):** `<app>-vMAJOR.MINOR.PATCH`; breaking API changes bump MAJOR. Earlier: `vMAJOR.MINOR.PATCH` | Warehouse split `warehouse-v1.0.0`, scoped identities `warehouse-v1.1.0`, orders contract/app `orders-v1.0.0`, per the proposal |
| Legacy tag | Annotated `legacy-main` at upstream `f15ef336693febf8b5109d211603ad6ea492f9c5`, named by full commit ID, never `main` | Created only in P1.1, after re-checking the upstream tip |
| Runtime compatibility | Adapter checks contract version; warehouse v1 checks envelope shape; mismatch means visible observe-only status | Not implemented by this record |
| Private-repo CI | Vendor contracts and fixtures; no implicit cross-repo clone or shared secret; live cross-repo checks run locally | App CI and access are verified once the app repos exist |
| Agent CI | **A (amended 2026-11-10):** Offline, Python 3.14, self-hosted Windows runner only, no deselection or model secrets; actions pinned by SHA. No GitHub-hosted runners (see the CI amendment) | Written in P1.1. The legacy workflow targets the retired layout and is red on `f15ef33` |
| Networks | Each app owns its fixed management network; the product joins it as external; host management listeners on loopback only | |
| Secrets | `~/.bounded-response-conf/secrets/<app>/`, one file per identity, outside every repo, minimum required mounts | |
| Branch protection | **A:** None enforced. Protection on private repos needs GitHub Pro or public visibility, and the team chose neither. The review rule below applies instead. | Revisit if a repo gains Pro or goes public; Person B's settings list (PRs, other-person review, required checks, stale-approval dismissal, no force pushes or deletions) is the starting point then |
| Sensitive-path review | **A:** The other person reviews, as for every other path. No CODEOWNERS file. | With two people, the author plus the reviewer means both have agreed |
| P1.1 start gate | **A:** P1.1 starts after the P0.7 architecture sign-off, following the §8 stage table, so P0.3–P0.6 come first | Stricter than P1.1's own dependency list (P0.1 and P0.2) |
| Where P0 documents merge | **A:** Every P0 output (P0.1–P0.6) merges into `rainem-bigChanges`, never into the current `main` | P1.1's ours-merge keeps only the working branch's tree, so anything merged into the old `main` first would be dropped |

Tags above are proposed release identities, not evidence of published releases.
No release tag was created or pushed. Contract copies, fixtures, sync scripts,
CI configuration, and runtime compatibility checks are future implementation.

Private app repositories are not readable by another repo's ordinary workflow
credential merely because one person can access both. The proposed offline CI
uses reviewed vendored artifacts; local live checks use explicit operator access.
Any future cross-repo credential would require a separate scope/access decision.
Person A, as upstream administrator, checked the agent repo's Actions settings;
see Person A's table above.

## Review rule (honor system)

Branch protection isn't enforced, so both people follow this rule in all three
repos:

1. Nobody pushes directly to `main`, or to `rainem-bigChanges` until P1.1 merges.
   Every change lands through a pull request.
2. The other person reviews and approves the pull request. The author doesn't
   merge without that approval.
3. Before merging, check that CI passed on the pull request's latest commit. CI
   isn't a required check, so this is done by hand. Until P1.1 restores CI, run
   the offline suite locally instead.
4. Use the merge method the task calls for. P1.1 needs **Create a merge commit**.
   Squash and rebase stay enabled in the repo settings, so choose deliberately.
5. No force pushes or deletions of shared branches or tags.

Contracts, policies and execution-path code follow the same rule. It replaces the
enforcement in the proposal's §3.2 rule 8 (branch protection and CODEOWNERS)
until a repo gains Pro or goes public.

## CODEOWNERS drafts (not installed)

Superseded by the review rule: Person A chose not to install CODEOWNERS. With one
review rule for every path and no branch protection, a CODEOWNERS file adds
nothing enforceable. Person B's drafts are kept in case a repo later gains GitHub
Pro or goes public. `@PERSON_A` would become `@andrewhe6`, and `@PERSON_B` would
become `@rainemendoza`. Each named owner must have write access in the relevant
repo. The wildcard keeps new files covered; explicit sensitive paths make review
intent visible. The flat-layout entries cover the current agent, and the
directory entries cover the proposal's gradual future layout.

Agent repo, proposed `.github/CODEOWNERS`:

```text
*                              @PERSON_A @PERSON_B
/.github/                      @PERSON_A @PERSON_B
/docs/contracts/               @PERSON_A @PERSON_B
/reference/                    @PERSON_A @PERSON_B
/integrations/                 @PERSON_A @PERSON_B
/product/                      @PERSON_A @PERSON_B
/adapter_service/              @PERSON_A @PERSON_B
/decision.py                   @PERSON_A @PERSON_B
/executor.py                   @PERSON_A @PERSON_B
/server.py                     @PERSON_A @PERSON_B
/warehouse_decision.py         @PERSON_A @PERSON_B
/warehouse_control.py          @PERSON_A @PERSON_B
/warehouse_grant.py            @PERSON_A @PERSON_B
/warehouse_executor.py         @PERSON_A @PERSON_B
```

Warehouse repo, proposed `.github/CODEOWNERS`:

```text
*                              @PERSON_A @PERSON_B
/.github/                      @PERSON_A @PERSON_B
/contract/                     @PERSON_A @PERSON_B
/service.py                    @PERSON_A @PERSON_B
/demo.py                       @PERSON_A @PERSON_B
/verify.py                     @PERSON_A @PERSON_B
/compose.yaml                  @PERSON_A @PERSON_B
```

Orders repo, proposed `.github/CODEOWNERS` (source layout is not yet decided):

```text
*                              @PERSON_A @PERSON_B
/.github/                      @PERSON_A @PERSON_B
/contract/                     @PERSON_A @PERSON_B
```

The wildcard covers future orders execution paths without inventing filenames.
GitHub accepts approval from **either** owner on a matching CODEOWNERS line;
listing two owners does not require two approvals. See [GitHub's CODEOWNERS
documentation](https://docs.github.com/en/repositories/managing-your-repositorys-settings-and-features/customizing-your-repository/about-code-owners#codeowners-and-branch-protection).
Required reviews and CI must be enforced by branch protection/rulesets, not by a
CODEOWNERS file. Feature eligibility depends on repository visibility and plan;
see [GitHub's protected-branch documentation](https://docs.github.com/en/repositories/configuring-branches-and-merges-in-your-repository/managing-protected-branches/about-protected-branches).

## Completion gate and next action

- **P0.1** is complete when [the baseline](https://github.com/andrewhe6/bounded-response-agent/blob/caee6209f005a18dd9ab6df415cb431c512e758d/docs/baseline/2026-11-baseline.md) merges.
- **P0.2** is complete when this record merges. Its branch-protection and
  CODEOWNERS steps are settled by the decisions above, so no repository settings
  change is needed.
- Both documents merge into `rainem-bigChanges` through one pull request. Person A
  authored the amendments, so Person B reviews it under the review rule. Merging
  it records Person B's agreement to the rows marked **A**.

P1.1 starts after these documents merge and the P0.7 review signs off, with the
P0.3–P0.6 outputs also merged into `rainem-bigChanges`. Person B runs it and
Person A reviews it. P1.1 should:

1. Re-check upstream `main` with `git ls-remote`. If it is no longer
   `f15ef336693febf8b5109d211603ad6ea492f9c5`, stop and redo the inventory.
2. Cut its branch from `rainem-bigChanges` after every P0 document has merged
   into it.
3. Name that full commit ID for the `legacy-main` tag and for
   `git merge -s ours`, never `main`.
4. List the retired paths in its pull request. `f15ef33` has 55 paths that the
   working branch lacks. P1.1 restores or rewrites 4 of them (`LICENSE`,
   `.github/workflows/ci.yml`, `config/overrides.example.toml`, `AGENTS.md`),
   which leaves 51 retired, including `.env.example`.
5. When restoring `config/overrides.example.toml`, drop its two comments about
   the retired planning flow (one-round planning and an 800-token cap). The
   flat-layout code does neither.
6. Take the plan's "otherwise" branch for the privacy test: P0.1 found no
   personal data, so the README deselection can simply be removed.
7. Merge with **Create a merge commit**, after Person A's review and a green run
   of the new CI.
