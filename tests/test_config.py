import pytest

from sdx_ws import Settings, SettingsError, config


@pytest.fixture(autouse=True)
def no_user_file(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "default_file", lambda: tmp_path / "home.toml")
    return tmp_path


def test_defaults_are_private():
    s = Settings.load()
    assert s.local_only is True
    assert (s.model, s.backend) == ("qwen2.5:7b", "ollama")


def test_file_then_overrides(no_user_file):
    (no_user_file / "home.toml").write_text('model = "a:1b"\nbackend = "sdx"\n')
    s = Settings.load(model="b:2b", backend=None)
    assert (s.model, s.backend) == ("b:2b", "sdx")


def test_file_with_windows_byte_order_mark(tmp_path):
    f = tmp_path / "x.toml"
    f.write_text('model = "a:1b"', encoding="utf-8-sig")
    assert Settings.load(f).model == "a:1b"


def test_file_in_current_folder_is_ignored(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "sdx-ws.toml").write_text("local_only = false")
    (tmp_path / "config.toml").write_text("local_only = false")
    assert Settings.load().local_only is True


@pytest.mark.parametrize("text", [
    'local_only = "false"', "model_timeout = true", "model_timeout = 0", "model_timeout = nan",
    'model = ""', "model = 5", "locl_only = true", "not toml",
])
def test_bad_values_are_refused(tmp_path, text):
    f = tmp_path / "x.toml"
    f.write_text(text)
    with pytest.raises(SettingsError):
        Settings.load(f)


def test_missing_named_file_is_an_error(tmp_path):
    with pytest.raises(SettingsError):
        Settings.load(tmp_path / "none.toml")
