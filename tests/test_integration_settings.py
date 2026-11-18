"""The private integration settings loader is strict and has safe defaults."""

from pathlib import Path

import pytest

from product import integration_settings as settings


def write(tmp_path, text):
    path = tmp_path / "integrations.toml"
    path.write_text(text, encoding="utf-8")
    return path


def test_missing_file_gives_defaults(tmp_path):
    loaded = settings.load_warehouse_settings(tmp_path / "absent.toml")
    assert loaded == settings.WarehouseSettings()
    assert loaded.read_url == "http://127.0.0.1:8765" and loaded.lab_dir is None
    assert loaded.contract == settings.SUPPORTED_CONTRACT


def test_default_path_is_private_and_isolated_in_tests():
    assert settings.INTEGRATIONS_PATH.name == "integrations.toml"
    assert "private-settings-absent" in str(settings.INTEGRATIONS_PATH)
    assert settings.load_warehouse_settings() == settings.WarehouseSettings()


def test_full_file_and_relative_lab_dir(tmp_path):
    path = write(tmp_path, '[warehouse]\nread_url = "http://localhost:9765/"\n'
                           f'lab_dir = "lab/warehouse"\ncontract = "{settings.SUPPORTED_CONTRACT}"\n')
    loaded = settings.load_warehouse_settings(path)
    assert loaded.read_url == "http://localhost:9765"
    assert loaded.lab_dir == tmp_path / "lab" / "warehouse"


def test_example_file_is_valid(tmp_path):
    example = Path(__file__).resolve().parents[1] / "config" / "integrations.example.toml"
    loaded = settings.load_warehouse_settings(example)
    assert loaded.read_url == settings.DEFAULT_READ_URL and loaded.lab_dir is not None
    assert loaded.contract == settings.SUPPORTED_CONTRACT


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
])
def test_invalid_settings_are_refused(tmp_path, text):
    path = write(tmp_path, text.replace("{c}", settings.SUPPORTED_CONTRACT))
    with pytest.raises(ValueError):
        settings.load_warehouse_settings(path)


def test_oversized_file_is_refused(tmp_path):
    path = write(tmp_path, "#" * (settings.MAX_SETTINGS_BYTES + 1))
    with pytest.raises(ValueError, match="size limit"):
        settings.load_warehouse_settings(path)


def test_byte_order_mark_is_accepted(tmp_path):
    path = tmp_path / "integrations.toml"
    path.write_text(f'[warehouse]\nlab_dir = "lab"\ncontract = "{settings.SUPPORTED_CONTRACT}"\n',
                    encoding="utf-8-sig")
    assert settings.load_warehouse_settings(path).lab_dir == tmp_path / "lab"


def test_the_watch_table_is_optional_and_strict(tmp_path):
    base = f'[warehouse]\ncontract = "{settings.SUPPORTED_CONTRACT}"\n'
    assert settings.load_watch_settings(tmp_path / "absent.toml") == settings.WatchSettings(5, 30)
    assert settings.load_watch_settings(write(tmp_path, base)) == settings.WatchSettings()
    path = write(tmp_path, base + "[watch]\nscan_seconds = 2\nundo_quiet_seconds = 600\n")
    assert settings.load_watch_settings(path) == settings.WatchSettings(2, 600)
    # The hourly cap was removed: an older file that still sets it keeps loading, and says so.
    retired = write(tmp_path, base + "[watch]\nhourly_model_calls = 99\n")
    assert settings.load_watch_settings(retired) == settings.WatchSettings(retired=("hourly_model_calls",))
    assert settings.load_warehouse_settings(path).contract == settings.SUPPORTED_CONTRACT
    example = Path(__file__).resolve().parents[1] / "config" / "integrations.example.toml"
    assert settings.load_watch_settings(example) == settings.WatchSettings()


@pytest.mark.parametrize("table", ["scan_seconds = 1", "scan_seconds = 31", "undo_quiet_seconds = 9", "undo_quiet_seconds = 601",
                                   "scan_seconds = 5.0", "scan_seconds = true", 'scan_seconds = "5"', "other = 1"])
def test_an_invalid_watch_table_invalidates_the_whole_file(tmp_path, table):
    path = write(tmp_path, f'[warehouse]\ncontract = "{settings.SUPPORTED_CONTRACT}"\n[watch]\n{table}\n')
    with pytest.raises(ValueError, match=r"\[watch\]"):
        settings.load_watch_settings(path)
    with pytest.raises(ValueError, match=r"\[watch\]"):
        settings.load_warehouse_settings(path)  # the lab settings refuse the same file
