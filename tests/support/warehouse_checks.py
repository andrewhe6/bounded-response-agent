"""The warehouse's detection checks and computed fields, as reviewed data."""

from __future__ import annotations

# The warehouse's checks (integrations/warehouse/rules.py), as reviewed data.
WAREHOUSE_CHECKS = {
    "process_unexpected": {"cases": [
        {"when": {"equals": {"path": "detail.approved_status", "value": "unknown"}}, "reason": "its approval is unknown"},
        {"when": {"not": {"row": {"baseline": "processes", "fields": {
            "host": "source_asset", "process": "detail.process", "approval": {"value": "approved"}}}}},
         "reason": "the baseline doesn't list it"},
        {"when": {"all": [{"present": "detail.account"}, {"not": {"row": {"baseline": "processes", "fields": {
            "host": "source_asset", "process": "detail.process", "account": "detail.account"}}}}]},
         "reason": "the baseline doesn't expect that account"}]},
    "flow_unapproved": {"cases": [
        {"when": {"not": {"row": {"baseline": "approved_flows", "fields": {
            "host": "workstation_id", "process": "detail.process", "destination": "detail.destination"}}}},
         "reason": "the baseline doesn't approve that path"}]},
    "read_unallowed": {"cases": [
        {"when": {"not": {"all": [
            {"in": {"path": "detail.process", "baseline": "inventory_reads.readers"}},
            {"equals": {"path": "detail.table", "baseline": "inventory_reads.table"}},
            {"not": {"equals": {"path": "detail.query", "value": "bulk_export"}}},
            {"at_most": {"path": "detail.rows", "baseline": "inventory_reads.max_rows"}}]}},
         "reason": "the baseline doesn't allow that read"}]},
}
WAREHOUSE_COMPUTED = {
    "as_account": {"format": {"path": "detail.account", "text": " as {value}", "default": ""}},
    "outcome_text": {"map": {"path": "outcome", "values": {"observed": "went through",
                                                           "denied": "was denied at the gateway"}, "default": "failed"}},
    "action_label": {"label": {"path": "detail.action"}},
}
