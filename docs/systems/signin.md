# The sign-in app and the SSH host

Two small systems that show how different sources attach the same way. Both live in
[bounded-response-docker](https://github.com/andrewhe6/bounded-response-docker), in `signin/` and
`authlog/`.

## The sign-in app

A small web app with synthetic accounts (`alice`, `bob`, `carol`, `dana` and `admin`). Every sign-in
attempt is the agent contract's standard `login` event, with the account tried and the client's address.
It serves agent contract 1.2.0 itself. Test clients use the documentation range `198.51.100.0/24`; nothing
is a real address or account.

| Item | Value |
| --- | --- |
| Mission | People can sign in to the demo app |
| Contract, web app | `127.0.0.1:8780`, `127.0.0.1:8782` |
| Attach it | `bounded-agent attach --yes --synthetic`, by its label `contract:8780` ([demo.md](../guides/demo.md#the-sign-in-app-and-the-ssh-host)) |
| Shipped manifest | `manifests/signin/` (attach by label drafts one instead) |

**What gets flagged.** S1, the standard rule `repeated_failed_logins`: five failed sign-ins from one
address within 60 seconds. S2: a sign-in that succeeds after three failures of the same account or address
within ten minutes. S3: one account's failed sign-ins from four addresses within five minutes. One refused
sign-in (R1) is a note, not a flag. The anomaly detector judges the rate of sign-in attempts. Each flag says
which techniques it is consistent with ([detection](../parts/detection.md#the-rules)).

**What can be done.**

| Action | What it does | Who authorizes it |
| --- | --- | --- |
| `rate_limit_logins` | Limits one client's sign-in attempts per minute, for a while. The app lifts it itself when its time is up, whether an instance runs or not | Automatic within the policy's limits; otherwise you |
| `disable_account` | Disables one account until it is enabled | You |
| `block_client` (1.1.0) | Refuses every request from one client for a while; the app lifts it | You |
| `end_sessions` (1.1.0) | Ends one account's sessions and holds its sign-ins for a while; the app lifts the hold | You |
| `reset_credential` (1.1.0) | The account must set a new password before it signs in; the app ends it once it does | You |
| `purge_sessions` (1.3.0) | Destroys one account's remembered sign-ins for good, so each of its devices signs in again in full. No undo (D74): only while `end_sessions` holds on that account, at most once a day | You, with one more acknowledgement |

The app refuses to limit its own health checker (`127.0.0.1`, `::1`) or to disable `admin`. It declares
both as protected targets, so a drafted policy protects them too, and the Policy Gate denies them before
anything is sent. The exact limits are in the
[action catalog](../reference/action-catalog.md#sign-in-app).

## The example in the part docs

Each [part doc](../README.md#how-it-works) has a short *In the example* box. They follow one incident on
this app:

1. Someone tries eight wrong passwords for `dana` from `198.51.100.7`.
2. The Detection agent flags rule S1 at the fifth failure.
3. The Investigation agent reports repeated failed sign-ins against one account.
4. The Response agent proposes to limit `198.51.100.7` to 3 attempts a minute for 5 minutes.
5. The Policy Gate judges it automatic: one client, in the test range, within five minutes.
6. The Execution agent applies it and verifies it from the app's own event and control state.
7. The follow-up finds it contained, and the incident closes. Five minutes later the app lifts the limit.

## The SSH host

A synthetic host, `bastion`, that writes Linux authentication lines. It serves no contract, so attach adds
an adapter that reads its output as `auth` lines. Each becomes a standard `login` event, and the same rule
S1 flags it. It offers no control: the system is observed only, and continued monitoring is the only
option.

| Item | Value |
| --- | --- |
| Attach it | `bounded-agent attach --yes --synthetic`, by its label `logs:auth` |
| Name | `bastion`, after its one labeled service |

## Tests

`tests/systems/test_signin_lab.py`, `tests/systems/test_authlog.py`, `tests/systems/test_usbc_demo.py` and
`tests/systems/test_loop.py` run both offline, from a vendored copy (`tests/fixtures/signin/`).

## Related docs

[Detection](../parts/detection.md) · [Policy Gate](../parts/policy-gate.md) ·
[Follow-up](../parts/follow-up.md)
