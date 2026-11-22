"""What the warehouse connector builds its parts from, in one place so tests can replace one.

The connector calls these through this module (`deps.WarehouseEvidence()` and so on) at the moment
it needs one, so a test can swap in the vendored lab's reader with
`monkeypatch.setattr(warehouse_deps, name, fake)`.
"""

from integrations.warehouse.adapter import WarehouseEvidence, read_docker
from integrations.warehouse.response import WarehouseResponseEvidence
from integrations.warehouse.executor import WarehouseExecutor

__all__ = ["WarehouseResponseEvidence", "WarehouseEvidence", "WarehouseExecutor", "read_docker"]
