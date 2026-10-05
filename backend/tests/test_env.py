import pytest

from config.env import load_env


def test_missing_required_setting_exits_naming_variable(monkeypatch, capsys):
    monkeypatch.delenv("POSTGRES_PASSWORD")
    with pytest.raises(SystemExit) as exc:
        load_env()
    assert exc.value.code == 1
    assert "POSTGRES_PASSWORD" in capsys.readouterr().err


def test_invalid_value_is_never_echoed(monkeypatch, capsys):
    monkeypatch.setenv("POSTGRES_PORT", "super-secret-value")
    with pytest.raises(SystemExit):
        load_env()
    err = capsys.readouterr().err
    assert "POSTGRES_PORT" in err
    assert "super-secret-value" not in err
