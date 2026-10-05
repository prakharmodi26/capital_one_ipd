import pytest

from config.env import load_env


@pytest.fixture(autouse=True)
def isolated_env(monkeypatch, tmp_path):
    """Start from a complete env and no .env file, so only the test's change matters."""
    monkeypatch.chdir(tmp_path)
    for key, value in {
        "DJANGO_SECRET_KEY": "x" * 40,
        "POSTGRES_DB": "db",
        "POSTGRES_USER": "u",
        "POSTGRES_PASSWORD": "p",
    }.items():
        monkeypatch.setenv(key, value)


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
