"""What the web app reaches outside itself: the model runs, the lab reads and writes, the journal.

Every module calls these through this module (`deps.WarehouseEvidence()` and so on), so a test can
replace one with `monkeypatch.setattr(deps, name, fake)`.
"""

from product.agent_store import AgentStore
from product.decision import run_live_decision
from product.integration_settings import load_watch_settings
from product.monitor import load_settings, run_live_monitor
from product.runtime_store import RuntimeJournal
from integrations.warehouse.adapter import WarehouseEvidence
from integrations.warehouse.decision import WarehouseDecisionEvidence
from integrations.warehouse.executor import WarehouseExecutor
from integrations.warehouse.grant import WarehouseGrantAuthority


def open_store() -> AgentStore:
    """The agent's database under runtime/; tests replace this with an in-memory store."""
    return AgentStore()


__all__ = ["AgentStore", "RuntimeJournal", "WarehouseDecisionEvidence", "WarehouseEvidence", "WarehouseExecutor",
           "WarehouseGrantAuthority", "load_settings", "load_watch_settings", "open_store", "run_live_decision",
           "run_live_monitor"]
