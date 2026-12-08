# The host helper

> **Untested** (D84): this helper has never run on a real host. Use it on a disposable virtual machine with
> synthetic data only, for a drill; real-system support is experimental.

A small program that lets Bounded Response watch a Linux host without containers, and refuse one client address at
its firewall for a while (REAL-3, decision [D79](../../docs/decisions/0014-real-targets.md)). It serves the agent
contract on `127.0.0.1` only, so the instance runs on the host too
([real systems](../../docs/guides/real-systems.md#linux-hosts-without-containers)).

| File | What it is |
| --- | --- |
| `host_helper.py` | The helper: reads sshd's sign-ins, serves the contract, runs `nft` for one table's two sets |
| `host.example.json` | Its configuration, to copy to `/etc/bounded-response-host/host.json` |
| `setup.nft` | The table and its two sets, loaded once by the host's owner |
| `bounded-response-host.service` | The systemd unit: its own user, only `CAP_NET_ADMIN`, hardened |

## Install it, on a disposable virtual machine first

As root, on the host:

```
useradd --system --no-create-home --shell /usr/sbin/nologin bounded-response
mkdir -p /opt/bounded-response-host /etc/bounded-response-host/secrets
cp host_helper.py setup.nft /opt/bounded-response-host/            # and contract_kit/, vendored
cp host.example.json /etc/bounded-response-host/host.json           # then edit it
nft -f /opt/bounded-response-host/setup.nft
```

Edit `host.json`: the system's name, the port, where sign-ins are read (`journal` or `auth_log`), and in `protected`
your own addresses, which are never refused. Then attach the helper from Bounded Response on the same host
(`bounded-agent attach http://127.0.0.1:8795 --real`), copy the tokens attach made into
`/etc/bounded-response-host/secrets/` (`read.token`, `control.token`, readable by `bounded-response` only), and start
the unit:

```
install -m 0644 bounded-response-host.service /etc/systemd/system/
systemctl daemon-reload && systemctl enable --now bounded-response-host
```

## What it never does

- It never runs a shell, and never runs a command but `nft` (on its own table's two sets), `ss` and `journalctl`, each
  with a fixed argument list.
- It never refuses loopback, link-local, multicast or unspecified addresses, an address `protected` names, or an
  address with an SSH session open to the host when the request comes; if it can't read the sessions, it refuses
  every address.
- A block lasts at most `max_duration_seconds` (an hour at most), and nft's own timeout ends it even if the helper
  stops; at its start the helper empties both sets.
- It listens on loopback only and prints nothing a token could be in.

To take it away: `systemctl disable --now bounded-response-host`, `nft delete table inet bounded_response`, and remove
the two folders and the user.
