"""The warehouse lab with order intake on its backup."""

from integrations.warehouse import actions
from warehouse_lab import lab  # noqa: F401 - a fixture


def on_backup(lab):
    """Trusted setup: order intake already moved to the backup (as an approved C5e would)."""
    lab.orders.operator("/control", {"run_id": lab.run, "action": "activate_backup",
                                     "target": actions.REGISTRY["activate_backup"].target})
