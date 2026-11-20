# Reviewed manifests

What the agent knows about each system that serves the [agent contract](../docs/contracts/agent-contract-v1/README.md)
(decision D20): `<system>/manifest.json` and the system's reviewed reference beside it. The
contract connector (`integrations/contract/`) runs the one the `[contract]` settings name.

`lock.json` pins each manifest's and reference's SHA-256 digest. A manifest that isn't pinned, or
whose bytes changed since, loads but observes only: no grant, human or policy, is issued for it. A
test recomputes every digest, so a change to a manifest or a reference lands with its new digest
in the same commit, after review. The format is in
[`integrations/contract/manifest.py`](../integrations/contract/manifest.py).

A system may also have a reviewed map beside its manifest, `<system>/map.json` (section S, decision
D28): the business functions the Mapper drafted from the flow graph and a person reviewed, with the
flows and services each depends on. It counts only when `lock.json` pins its digest as the system's
`map` and the manifest itself is pinned; otherwise a flow no reviewed baseline covers only adds
caution. A draft (`drafts/<system>/map.json` in the private configuration folder, with its
`MAP-TODO.md`) can't be pinned as it is. The format is in
[`product/flowmap.py`](../product/flowmap.py).
