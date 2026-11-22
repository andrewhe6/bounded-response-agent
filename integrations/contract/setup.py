"""The contract connector's setup hooks (O1c, O5): its `[contract]` table, its checks, no launcher.

The setup checker asks these, with the standard library alone: whether the settings name a
reviewed manifest, whether the lock pins it, whether the token files are there (never printed),
and, live, whether the system answers `/ready` as the system its manifest describes, with the
manifest's actions on `/capabilities`. A contract system is started and stopped with its own
tools, so there is no launcher.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Mapping

from integrations.contract import settings as contract_settings
from integrations.contract.manifest import load
from product import paths
from product.integration import Check


class ContractSetup:
    id = contract_settings.NAME

    def settings(self, table: Mapping[str, Any], base: Path) -> contract_settings.ContractSettings:
        return contract_settings.validate(table, base)

    def served(self) -> str:
        """What the instance's runtime folder is bound to (product.integration.served_system): the connector and
        the system its settings name."""
        try:
            return f"{self.id}/{contract_settings.load_contract_settings().system}"
        except ValueError:
            return self.id

    def checks(self, *, live: bool) -> list[Check]:
        hint = paths.config_hint()
        try:
            settings = contract_settings.load_contract_settings()
        except ValueError as error:
            return [Check("FAIL", "Contract settings", f"integrations.toml: {error}",
                          f"Edit the [contract] table in {hint}/integrations.toml.")]
        results = [Check("OK", "Contract settings", f"system {settings.system}; reads {settings.read_url}; "
                                                    f"controls {settings.control_url}")]
        try:
            manifest = load(settings.system, local=settings.manifest == "local")
        except ValueError as error:
            fix = (f"Draft it: bounded-agent draft {settings.system}, then review it: bounded-agent review "
                   f"{settings.system}." if settings.manifest == "local" else
                   "Add the system's reviewed manifest and reference under manifests/ and pin them in "
                   "manifests/lock.json.")
            return results + [Check("FAIL", "Manifest", str(error), fix)]
        results.append(Check("OK", "Manifest", f"{manifest.data['title']}: {len(manifest.actions)} actions, "
                                               f"pinned in {manifest.lock_name}")
                       if manifest.pinned else
                       Check("WARN", "Manifest", f"{manifest.data['title']}: watching; not yet allowed to act"
                                                 + (f" (bounded-agent review {settings.system})"
                                                    if settings.manifest == "local" else ""),
                             f"Review it and pin it: bounded-agent review {settings.system}."
                             if settings.manifest == "local" else
                             "Have the manifest and its reference reviewed, then pin their digests in "
                             "manifests/lock.json."))
        for name, path in (("Read token", settings.read_token_file), ("Control token", settings.control_token_file)):
            if path is None:
                results.append(Check("OK" if name == "Read token" else "WARN", name, "not set" + (
                    "; reads go without a token" if name == "Read token" else ": no control can be sent"),
                    f"Set {name.lower().replace(' ', '_')}_file in the [contract] table."))
                continue
            try:
                contract_settings.read_token(path)
                results.append(Check("OK", name, f"{path.name} holds one token (not shown)"))
            except ValueError as error:
                results.append(Check("FAIL", name, str(error), f"Put the token on one line of {path.name}."))
        if live:
            results.append(self._live(settings, manifest))
        return results

    @staticmethod
    def _live(settings: contract_settings.ContractSettings, manifest: Any) -> Check:
        try:
            from integrations.contract.client import ContractClient
            from integrations.contract.scan import compatible
        except ImportError:
            return Check("FAIL", "System", "Bounded Response's modules can't be imported", "Install the requirements first.")
        client = ContractClient(settings)
        try:
            ready = client.read("/ready")
            if ready["system"] != manifest.system:
                return Check("FAIL", "System", f"it answers as {ready['system']}, not {manifest.system}",
                             "Point read_url at the system the manifest describes.")
            if not compatible(manifest, client.read("/capabilities")):
                return Check("FAIL", "System", "its capabilities differ from the pinned manifest",
                             "Review the manifest against the system's /capabilities.")
        except ValueError as error:
            kind = getattr(error, "kind", "invalid")
            return Check("WARN" if kind == "no_run" else "FAIL", "System", kind.replace("_", " "), str(error))
        return Check("OK", "System", f"agent contract {ready['contract_version']}, run "
                                     f"{(ready['run_id'] or 'none')[:8]}..., capabilities match the manifest")

    def launcher(self) -> None:
        return None
