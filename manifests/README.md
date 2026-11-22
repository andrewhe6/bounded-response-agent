# Reviewed manifests

What Bounded Response knows about each system that serves the
[agent contract](../docs/contracts/agent-contract-v1/README.md): `<system>/manifest.json`, and the
system's reference beside it. The contract connector (`integrations/contract/`) runs the one that the
`[contract]` settings name.

- **`lock.json` pins every digest.** A manifest that isn't pinned, or whose bytes changed, still loads but
  observes only: no grant is issued for it. A test recomputes every digest, so a change lands with its new
  digest in the same commit, after review. The format is in
  [`integrations/contract/manifest.py`](../integrations/contract/manifest.py).
- **A map may sit beside it**, `<system>/map.json`: the business functions that the Mapper agent drafted
  and you reviewed. It counts only when `lock.json` pins it and the manifest itself is pinned. A draft
  (`drafts/<system>/map.json` in the private folder) can't be pinned as it is. The format is in
  [`product/flowmap.py`](../product/flowmap.py).

A system that `bounded-agent attach` connects keeps its manifest in its own folder instead, pinned by the
local lock ([attach.md](../docs/guides/attach.md#4-let-it-act-review-and-pin)).
