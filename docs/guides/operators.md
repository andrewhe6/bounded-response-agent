# More than one operator

Bounded Response starts with one person: whoever uses this computer answers its requests, from the dashboard, the
terminal or the hub. When a small team shares it, list each person as an operator. Every dashboard and the hub then
ask who you are, each answer and change records who made it, and each person can do only what their role allows
(TRUST-1, decision [D77](../decisions/0012-trust.md)). List them on a computer that more than one account uses, too:
with no one listed, anyone who can reach this computer's `127.0.0.1` can open the page and answer
([T82](../reference/threat-model.md)).

## 1. List the operators

At this computer's terminal (a password is typed twice, at a prompt that doesn't show it):

```sh
bounded-agent operator add ada --role admin
bounded-agent operator add bo --role approver
bounded-agent operator add cy --role viewer
bounded-agent operator list
```

The first operator must be an admin. Adding them turns sign-in on for every dashboard and the hub on this computer,
at once: a page that was open asks to sign in at its next request. The list is `operators.json` in the private
folder, with a scrypt hash of each password and never the password itself.

| Role | May |
| --- | --- |
| **viewer** | Read every view: the incidents, the evidence, the audit, the history, the trends |
| **approver** | Also answer requests (approve, reject, choose another option), ask for and answer an undo or a repair, dismiss an expired request, mark a flag expected and start an analysis |
| **admin** | Also change the mode, switch the watch, disable and enable, draft the policy, relearn the rates and map again; on the hub, start, stop, attach, review, pin, detach and set autostart |

Each instance checks the role on every route it serves, so a page can't do more than its operator may. The page
shows who is signed in; a change your role can't make is refused, and the page says why.

| To | Run |
| --- | --- |
| Change a password (that operator's sessions end) | `bounded-agent operator password bo` |
| Choose whom the terminal acts as | `bounded-agent operator local ada` (by default the first admin) |
| Remove an operator (their sessions end) | `bounded-agent operator remove cy` |
| Turn sign-in off | Remove everyone; the last admin goes last |

The terminal holds the instance's local API token, which only this computer's user can read, so it doesn't sign
in: it acts as the computer's own operator, with that operator's role. The hub signs in like a dashboard and names
its operator to each instance it reaches, which checks that operator's role again.

## 2. Sign in

Open a dashboard or the hub as usual. It shows a sign-in page at the same address; after sign-in, the page itself.
A session lasts until you sign out, 30 minutes without a request, 12 hours in all, or until the instance or the hub
restarts. Five wrong passwords for one name make the next tries wait, longer each time, and so do many wrong ones
for any names at once.

## 3. Reach it from another computer

The dashboards and the hub listen on this computer's loopback only, and Bounded Response serves no TLS. Another
operator reaches one through an SSH tunnel that keeps the port the same, because each page checks the address it
is asked for:

```sh
ssh -N -L 8000:127.0.0.1:8000 you@this-computer       # then open http://127.0.0.1:8000 there
```

Name each port you need (a dashboard's, the hub's) with its own `-L`. Across a private network such as Tailscale,
use the same tunnel to the computer's private address; never publish the port itself. A tunnel only carries the
page: the other operator still signs in with their own name and password.

## If something goes wrong

| What you see | Why, and what to do |
| --- | --- |
| *Sign in again: your session ended* | Idle 30 minutes, 12 hours in all, a restart, a new password, or you were removed. Sign in again |
| *That needs the approver role* (or admin) | Your role can't make that change. An admin can change it: remove and add you again with another role |
| *Too many failed sign-ins* | Wait the seconds it names |
| *The list of operators can't be read* | `operators.json` is damaged, so nobody is let in. Fix it, or move it away to turn sign-in off, then add the operators again |
| The page asks nothing, though someone is listed | It runs with another private folder (`BRA_CONFIG_DIR`); the list is per private folder |

## Related docs

[Answering requests](../parts/answering-requests.md) · [Commands](../reference/commands.md) ·
[Threat model](../reference/threat-model.md) (T62 to T65)
