"""The private integration settings loader is strict and has safe defaults."""

from pathlib import Path

import pytest

from integrations.warehouse import settings as warehouse
from product import integration_settings as settings


def write(tmp_path, text):
    path = tmp_path / "integrations.toml"
    path.write_text(text, encoding="utf-8")
    return path


def test_missing_file_gives_defaults(tmp_path):
    loaded = warehouse.load_warehouse_settings(tmp_path / "absent.toml")
    assert loaded == warehouse.WarehouseSettings()
    assert loaded.read_url == "http://127.0.0.1:8765" and loaded.lab_dir is None
    assert loaded.contract == warehouse.SUPPORTED_CONTRACT


def test_default_path_is_private_and_isolated_in_tests():
    assert settings.INTEGRATIONS_PATH.name == "integrations.toml"
    assert "private-settings-absent" in str(settings.INTEGRATIONS_PATH)
    assert warehouse.load_warehouse_settings() == warehouse.WarehouseSettings()


def test_full_file_and_relative_lab_dir(tmp_path):
    path = write(tmp_path, '[warehouse]\nread_url = "http://localhost:9765/"\n'
                           f'lab_dir = "lab/warehouse"\ncontract = "{warehouse.SUPPORTED_CONTRACT}"\n')
    loaded = warehouse.load_warehouse_settings(path)
    assert loaded.read_url == "http://localhost:9765"
    assert loaded.lab_dir == tmp_path / "lab" / "warehouse"


def test_example_file_is_valid(tmp_path):
    example = Path(__file__).resolve().parents[2] / "config" / "integrations.example.toml"
    loaded = warehouse.load_warehouse_settings(example)
    assert loaded.read_url == warehouse.DEFAULT_READ_URL and loaded.lab_dir is not None
    assert loaded.contract == warehouse.SUPPORTED_CONTRACT


@pytest.mark.parametrize("text", [
    "",
    "[warehouse]\n",
    '[warehouse]\ncontract = "0"\n',
    '[warehouse]\ncontract = "1"\n',
    '[warehouse]\ncontract = 1\n',
    '[warehouse]\ncontract = "{c}"\nextra = 1\n',
    '[warehouse]\ncontract = "{c}"\n[orders]\ncontract = "1"\n',
    'warehouse = "flat"\n',
    '[warehouse]\ncontract = "{c}"\nread_url = "http://192.0.2.10:8765"\n',
    '[warehouse]\ncontract = "{c}"\nread_url = "https://127.0.0.1:8765"\n',
    '[warehouse]\ncontract = "{c}"\nread_url = "http://127.0.0.1"\n',
    '[warehouse]\ncontract = "{c}"\nread_url = "http://user:pw@127.0.0.1:8765"\n',
    '[warehouse]\ncontract = "{c}"\nread_url = "http://127.0.0.1:8765/events"\n',
    '[warehouse]\ncontract = "{c}"\nread_url = "http://127.0.0.1:8765/?x=1"\n',
    '[warehouse]\ncontract = "{c}"\nread_url = "http://127.0.0.1:99999"\n',
    '[warehouse]\ncontract = "{c}"\nlab_dir = 7\n',
    '[warehouse]\ncontract = "{c}"\nlab_dir = ""\n',
    'not toml',
    '[kiosk]\nrun_id = "k"\n',  # another connector's settings: never read as the warehouse's defaults
])
def test_invalid_settings_are_refused(tmp_path, text):
    path = write(tmp_path, text.replace("{c}", warehouse.SUPPORTED_CONTRACT))
    with pytest.raises(ValueError):
        warehouse.load_warehouse_settings(path)


def test_the_settings_name_their_one_connector(tmp_path):
    # O1a: the core reads which connector the one connector table names, and hands that table, as
    # written, to the connector; relative paths resolve beside the file.
    assert settings.connector_table(tmp_path / "absent.toml") == settings.ConnectorTable(None, {}, tmp_path)
    found = settings.connector_table(write(tmp_path, '[kiosk]\nrun_id = "k-1"\n[watch]\nscan_seconds = 7\n'))
    assert (found.name, dict(found.table), found.base) == ("kiosk", {"run_id": "k-1"}, tmp_path)
    assert settings.load_watch_settings(tmp_path / "integrations.toml").scan_seconds == 7
    for text in ("", "[watch]\n", '[kiosk]\n[warehouse]\ncontract = "3"\n', "[Kiosk]\n", "[kiosk-1]\n",
                 'kiosk = "flat"\n', "[kiosk]\n[detection]\nwarmup_seconds = 1\n"):
        with pytest.raises(ValueError):
            settings.connector_table(write(tmp_path, text))


def test_oversized_file_is_refused(tmp_path):
    path = write(tmp_path, "#" * (settings.MAX_SETTINGS_BYTES + 1))
    with pytest.raises(ValueError, match="size limit"):
        warehouse.load_warehouse_settings(path)


def test_byte_order_mark_is_accepted(tmp_path):
    path = tmp_path / "integrations.toml"
    path.write_text(f'[warehouse]\nlab_dir = "lab"\ncontract = "{warehouse.SUPPORTED_CONTRACT}"\n',
                    encoding="utf-8-sig")
    assert warehouse.load_warehouse_settings(path).lab_dir == tmp_path / "lab"


def test_the_watch_table_is_optional_and_strict(tmp_path):
    base = f'[warehouse]\ncontract = "{warehouse.SUPPORTED_CONTRACT}"\n'
    assert settings.load_watch_settings(tmp_path / "absent.toml") == settings.WatchSettings(2, 30)
    assert settings.load_watch_settings(write(tmp_path, base)) == settings.WatchSettings()
    path = write(tmp_path, base + "[watch]\nscan_seconds = 2\nundo_quiet_seconds = 600\n")
    assert settings.load_watch_settings(path) == settings.WatchSettings(2, 600)
    # The hourly cap was removed: an older file that still sets it keeps loading, and says so.
    retired = write(tmp_path, base + "[watch]\nhourly_model_calls = 99\n")
    assert settings.load_watch_settings(retired) == settings.WatchSettings(retired=("hourly_model_calls",))
    assert warehouse.load_warehouse_settings(path).contract == warehouse.SUPPORTED_CONTRACT
    example = Path(__file__).resolve().parents[2] / "config" / "integrations.example.toml"
    assert settings.load_watch_settings(example) == settings.WatchSettings()


@pytest.mark.parametrize("table", ["scan_seconds = 1", "scan_seconds = 31", "undo_quiet_seconds = 9", "undo_quiet_seconds = 601",
                                   "scan_seconds = 5.0", "scan_seconds = true", 'scan_seconds = "5"', "other = 1"])
def test_an_invalid_watch_table_invalidates_the_whole_file(tmp_path, table):
    path = write(tmp_path, f'[warehouse]\ncontract = "{warehouse.SUPPORTED_CONTRACT}"\n[watch]\n{table}\n')
    with pytest.raises(ValueError, match=r"\[watch\]"):
        settings.load_watch_settings(path)
    with pytest.raises(ValueError, match=r"\[watch\]"):
        warehouse.load_warehouse_settings(path)  # the lab settings refuse the same file
