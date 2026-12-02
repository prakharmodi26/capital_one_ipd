import pytest

from alignlyphotos import ModelUnavailable, OpenAICompatibleModel


def test_from_env_reads_the_backend_variables(monkeypatch):
    monkeypatch.setenv("VISION_MODEL_BASE_URL", "http://qwen.local/v1")
    monkeypatch.setenv("VISION_MODEL_API_KEY", "key")
    monkeypatch.setenv("VISION_MODEL_NAME", "qwen3-vl")
    model = OpenAICompatibleModel.from_env()
    assert (model.base_url, model.model) == ("http://qwen.local/v1", "qwen3-vl")


def test_missing_settings_fail_before_any_network_call():
    model = OpenAICompatibleModel(base_url="", api_key="", model="")
    with pytest.raises(ModelUnavailable) as err:
        model.complete([], {})
    assert err.value.kind == "not_configured"
