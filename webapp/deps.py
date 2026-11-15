"""What the web app reaches outside itself: the model runs, the lab reads and writes, the journal.

Every module calls these through this module (`deps.WarehouseEvidence()` and so on), so a test can
replace one with `monkeypatch.setattr(deps, name, fake)`.
"""

from decision import run_live_decision
from monitor import load_settings, run_live_monitor
from runtime_store import RuntimeJournal
from warehouse_adapter import WarehouseEvidence
from warehouse_decision import WarehouseDecisionEvidence
from warehouse_executor import WarehouseExecutor
from warehouse_grant import WarehouseGrantAuthority

__all__ = ["RuntimeJournal", "WarehouseDecisionEvidence", "WarehouseEvidence", "WarehouseExecutor",
           "WarehouseGrantAuthority", "load_settings", "run_live_decision", "run_live_monitor"]
