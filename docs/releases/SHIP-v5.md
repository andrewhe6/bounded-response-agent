# v5.0.0: the release, record

Task SHIP-4 of [the checklist](https://github.com/andrewhe6/bounded-response-agent/blob/b74ae3de4034555f140cf1765f1b2cd47aa19d94/CHECKLIST.md#ship-one-public-release) (decisions D57, D61, D62). The first
release since `v1.0.0`: `v2.0.0` to `v4.0.0` were planned and never tagged (D57), so `v5.0.0` carries every section
built since the MVP. Nothing is published to a registry (D24).

## What is in it

| Section | What it added | Record |
| --- | --- | --- |
| N. Product | The connector core, rules as data and learned anomalies, three modes, the operations journal and the writer lease, the headless watch | [N-product.md](N-product.md) |
| O. Connectable systems | Agent contract 1.0.0 and its kit, reviewed manifests, the document portal, the warehouse through its adapter | [Q-attach.md](Q-attach.md) |
| S. The Mapper | The flow graph, draft and pinned maps, caution before review | [S-mapper.md](S-mapper.md) |
| Q. Attach to any system | Install like a program, `bounded-agent attach` and `review`, agent contracts 1.1.0 and 1.2.0, the Policy Gate and the inbox, answers from the terminal and the hub, one loop | [Q-attach.md](Q-attach.md) |
| X. The cleanup | One glossary, one doc per part, long runs | [X-cleanup.md](X-cleanup.md) |
| Z. Reliability | Every flag has an answer, from every place; the rest of a long run | [Z-reliability.md](Z-reliability.md) |
| U. Decision history | What came of each decision, and the next one more careful for it | [U-history.md](U-history.md) |
| T. Attack knowledge | ATT&CK and D3FEND, pinned; plans trusted code works out; agent contract 1.3.0 | [T-techniques.md](T-techniques.md) |
| L. The attack range | Its reviewed manifest, and its matrix | [L-range.md](L-range.md) |
| H. Hardening | Prompt injection measured, what the model sees, the hashed lock, chained records | [H-hardening.md](H-hardening.md) |

The version moved to `5.0.0` in `pyproject.toml`, `product/__init__.py`, both installers, the README, the install
guide and the three tests that check them. The lock is unchanged: 33 packages, sha256
`c4b99bf14f9b9a290861e4b56e4e20595eb83ff64149acb079062b3394399d64`.

## The release gate

`dev/release_check.py --labs ../bounded-response-docker --docker` (SHIP-3) on 2026-11-25, at agent `cf1f0e2` with
the version moved, and the lab's `main` at `b30ea3a` (every app at its released tag). The warehouse's console ran
on 8768 (`LAB_CONSOLE_PORT`): another program holds 8767 on this computer, and the first run stopped there.

| Step | Result |
| --- | --- |
| The offline suite, nothing deselected | 2428 passed |
| ruff | clean |
| The lock (`dev/lock.py --check`) | current |
| The audit (`dev/lock.py --audit`, pip-audit) | No known vulnerabilities found |
| The wheel | `bounded_response_agent-5.0.0-py3-none-any.whl`, installed as the installers install it into a scratch tool folder, naming 5.0.0 and the lock's digest |
| The lab's own tests | 4 passed |

| Lab | In process | `--local` | In Docker |
| --- | --- | --- | --- |
| warehouse (with the adapter's reads) | 24 | 24 | 24 |
| portal | 30, 2 skipped | 16 | 14, 2 skipped |
| signin | 28 | 28 | 9, 1 skipped |
| authlog | 3 | 3 | 2 |
| range | 72 | 84 | 19, 1 skipped |

The skips are the labs' own: the portal's examples are rewritten only with `--capture`, and in Docker the sign-in
app's and the range's control checks need the identities attach provisions, which a gate's project of its own
doesn't have. With them, for SHIP-2, the range passed 52 in Docker.

## The release

[`v5.0.0`](https://github.com/andrewhe6/bounded-response-agent/releases/tag/v5.0.0) is tagged on `a27f7b3`, the merge of
agent pull request [#28](https://github.com/andrewhe6/bounded-response-agent/pull/28), and was released on 2026-11-25
as the latest release. The wheel was built from that commit's files (`git archive`), as the gate builds it. Each
asset downloaded back from the release with the same digest:

| Asset | SHA-256 |
| --- | --- |
| `bounded_response_agent-5.0.0-py3-none-any.whl` | `c21882f9a573f8005cae3a51190b9c04398ff1f026b0a5c0f36d28c4be67a5e7` |
| `install.ps1` | `19d1199bcca977f07d58c82b77730e96f10ebfaef510babc914b52b11074bace` |
| `install.sh` | `58371d63e82bce5fd0c2ee62fa2c42b6680ec0d1606e626da42f429e3430992f` |
| `requirements.lock` | `c4b99bf14f9b9a290861e4b56e4e20595eb83ff64149acb079062b3394399d64` |

## Left for a person

- SHIP-5: the repositories made public, then the one-line installers on Windows, macOS and Linux, and
  `install.ps1` where uv isn't installed yet. Until then the release's assets need a sign-in to download.
- SHIP-6: someone outside the team installs it and attaches it, following only the guides.
- The live milestone (LIVE-1 to LIVE-10), on this release.
