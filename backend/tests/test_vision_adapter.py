"""The model boundary: error classification, finish reasons, request ids and the probe."""

from unittest.mock import MagicMock

import httpx
import pytest
from openai import APIConnectionError, APIStatusError, APITimeoutError
from pydantic import SecretStr

from shared import vision
from shared.model_cap import CallOrigin
from shared.vision import ModelBudgetExceeded, ModelUnavailable, QwenAdapter

REQUEST = httpx.Request("POST", "https://model.invalid/v1/chat/completions")


@pytest.fixture(autouse=True)
def configured(settings):
    settings.VISION_MODEL_BASE_URL = "https://model.invalid/v1"
    settings.VISION_MODEL_API_KEY = SecretStr("fake-key")
    settings.VISION_MODEL_NAME = "fake-model"


def install(monkeypatch, *, create=None, models=None):
    client = MagicMock()
    client.__enter__.return_value = client
    if create is not None:
        client.chat.completions.create.side_effect = create
    if models is not None:
        client.models.list.side_effect = models
    constructor = MagicMock(return_value=client)
    monkeypatch.setattr("shared.vision.OpenAI", constructor)
    return client, constructor


def status_error(status, message="Failed."):
    return APIStatusError(message, response=httpx.Response(status, request=REQUEST), body=None)


@pytest.mark.parametrize(
    ("error", "kind", "status", "outage"),
    [
        (APIConnectionError(request=REQUEST), "connection", None, True),
        (APITimeoutError(request=REQUEST), "timeout", None, True),
        (status_error(429), "http", 429, False),
        (status_error(503), "http", 503, True),
        (status_error(500), "http", 500, True),
        (status_error(502), "http", 502, True),
        (status_error(400, "Invalid image payload."), "http", 400, False),
        (status_error(401), "http", 401, False),
    ],
)
def test_provider_errors_are_classified_without_carrying_any_payload(
    monkeypatch, error, kind, status, outage
):
    install(monkeypatch, create=error)
    with pytest.raises(ModelUnavailable) as raised:
        QwenAdapter(CallOrigin.LIVE).complete([{"role": "user", "content": "private-payload"}], {})
    assert (raised.value.kind, raised.value.status_code, raised.value.outage) == (
        kind,
        status,
        outage,
    )
    assert "private-payload" not in str(raised.value)


def test_a_timeout_is_not_mistaken_for_a_plain_connection_error(monkeypatch):
    # APITimeoutError is a subclass of APIConnectionError in the SDK.
    assert issubclass(APITimeoutError, APIConnectionError)
    install(monkeypatch, create=APITimeoutError(request=REQUEST))
    with pytest.raises(ModelUnavailable) as raised:
        QwenAdapter(CallOrigin.LIVE).complete([], {})
    assert raised.value.kind == "timeout"


def test_nothing_is_configured_means_unavailable(settings, caplog):
    settings.VISION_MODEL_BASE_URL = ""
    with pytest.raises(ModelUnavailable) as raised:
        QwenAdapter(CallOrigin.LIVE).complete([], {})
    assert raised.value.kind == "not_configured" and not raised.value.outage
    assert caplog.records[0].model_failure == "not_configured"


def reply_with(finish_reason="stop", content='{"a": 1}', request_id="req-abc"):
    reply = MagicMock()
    reply.choices[0].finish_reason = finish_reason
    reply.choices[0].message.content = content
    reply.choices[0].logprobs = None
    reply.model = "fake-model-returned"
    reply._request_id = request_id
    return reply


def test_the_reply_carries_the_finish_reason_and_the_request_id(monkeypatch):
    install(monkeypatch, create=lambda **kw: reply_with())
    result = QwenAdapter(CallOrigin.LIVE).complete([], {}, name="x")
    assert result.finish_reason == "stop" and result.request_id == "req-abc"
    assert result.requested_model == "fake-model" and result.returned_model == "fake-model-returned"


@pytest.mark.parametrize("finish_reason", ["length", "content_filter"])
def test_callers_that_check_the_reply_themselves_get_it_back_unfiltered(monkeypatch, finish_reason):
    install(monkeypatch, create=lambda **kw: reply_with(finish_reason, content="cut off"))
    result = QwenAdapter(CallOrigin.LIVE).complete([], {}, require_stop=False)
    assert result.finish_reason == finish_reason and result.content == "cut off"
    with pytest.raises(ModelBudgetExceeded if finish_reason == "length" else ModelUnavailable):
        QwenAdapter(CallOrigin.LIVE).complete([], {})  # request-time callers keep the old behavior


def test_a_missing_request_id_reads_as_empty(monkeypatch):
    reply = reply_with()
    reply._request_id = None
    reply.id = None
    install(monkeypatch, create=lambda **kw: reply)
    assert QwenAdapter(CallOrigin.LIVE).complete([], {}).request_id == ""


def test_without_a_request_id_header_the_completion_id_names_the_call(monkeypatch):
    reply = reply_with()  # vLLM sends no x-request-id header; its body carries the id
    reply._request_id = None
    reply.id = "chatcmpl-abc123"
    install(monkeypatch, create=lambda **kw: reply)
    assert QwenAdapter(CallOrigin.LIVE).complete([], {}).request_id == "chatcmpl-abc123"


def test_logprobs_are_only_requested_when_asked_for(monkeypatch):
    client, _ = install(monkeypatch, create=lambda **kw: reply_with())
    QwenAdapter(CallOrigin.LIVE).complete([], {})
    assert "logprobs" not in client.chat.completions.create.call_args.kwargs
    QwenAdapter(CallOrigin.LIVE).complete([], {}, logprobs=True)
    kwargs = client.chat.completions.create.call_args.kwargs
    assert kwargs["logprobs"] is True and kwargs["top_logprobs"] == 20
    assert kwargs["temperature"] == 0


def test_the_call_uses_the_configured_model_name_and_timeout(monkeypatch, settings):
    client, constructor = install(monkeypatch, create=lambda **kw: reply_with())
    settings.VISION_MODEL_NAME = "another-model"
    QwenAdapter(CallOrigin.LIVE).complete([], {}, timeout=42)
    assert client.chat.completions.create.call_args.kwargs["model"] == "another-model"
    assert constructor.call_args.kwargs["timeout"] == 42
    assert constructor.call_args.kwargs["max_retries"] == 0


# ---------- the probe ----------


@pytest.mark.parametrize(
    ("error", "answered"),
    [
        (None, True),
        (status_error(401), True),  # a refused key is still an answer
        (status_error(404), True),
        (status_error(503), False),
        (status_error(500), False),
        (APIConnectionError(request=REQUEST), False),
        (APITimeoutError(request=REQUEST), False),
    ],
)
def test_the_probe_counts_any_http_answer_below_500_as_the_model_being_up(
    monkeypatch, error, answered
):
    client, _ = install(monkeypatch, models=error)
    assert vision.model_answers() is answered
    client.models.list.assert_called_once()


def test_the_probe_is_false_when_nothing_is_configured(settings):
    settings.VISION_MODEL_BASE_URL = ""
    assert vision.model_answers() is False


# --- the shared cap on concurrent model calls -----------------------------------------


def test_the_call_holds_a_slot_for_the_http_call_only(monkeypatch, slots_in_use):
    seen = {}

    def create(**kwargs):
        seen["during"] = slots_in_use()
        return reply_with()

    install(monkeypatch, create=create)
    QwenAdapter(CallOrigin.LIVE).complete([], {})
    assert seen["during"] == 1
    assert slots_in_use() == 0


def test_the_slot_is_freed_when_the_call_fails(monkeypatch, slots_in_use):
    install(monkeypatch, create=APIConnectionError(request=REQUEST))
    with pytest.raises(ModelUnavailable):
        QwenAdapter(CallOrigin.LIVE).complete([], {})
    assert slots_in_use() == 0


def test_the_slot_expires_a_margin_after_the_call_timeout(monkeypatch):
    from shared import model_cap

    expiry = {}

    def create(**kwargs):
        ((member, score),) = model_cap._client().zrange(model_cap.SLOTS_KEY, 0, -1, withscores=True)
        expiry["left"] = score - model_cap._server_time(model_cap._client())
        return reply_with()

    install(monkeypatch, create=create)
    QwenAdapter(CallOrigin.LIVE).complete([], {}, timeout=180)
    assert 180 < expiry["left"] <= 180 + model_cap.HOLD_MARGIN_SECONDS


def test_a_full_cap_is_busy_not_an_outage(monkeypatch, settings, caplog):
    from shared import model_cap
    from shared.vision import ModelBusy

    settings.MODEL_CALL_CAP = 1
    settings.MODEL_CALL_LIVE_RESERVE = 0
    settings.MODEL_CALL_WAIT_SECONDS = 0
    client, _ = install(monkeypatch, create=lambda **kw: reply_with())
    with model_cap.model_slot(model_cap.CallOrigin.LIVE, timeout=180):
        with pytest.raises(ModelBusy) as raised:
            QwenAdapter(CallOrigin.LIVE).complete(
                [{"role": "user", "content": "private-payload"}], {}
            )
    assert raised.value.kind == "busy" and not raised.value.outage
    assert isinstance(raised.value, ModelUnavailable)
    client.chat.completions.create.assert_not_called()  # the model was never asked
    assert caplog.records[-1].model_failure == "busy"
    assert "private-payload" not in str(raised.value)


def test_only_live_calls_may_use_the_live_reserve(monkeypatch, settings):
    from shared import model_cap
    from shared.vision import ModelBusy

    settings.MODEL_CALL_CAP = 2
    settings.MODEL_CALL_LIVE_RESERVE = 1
    settings.MODEL_CALL_WAIT_SECONDS = 0
    settings.MODEL_CALL_TEST_WAIT_SECONDS = 0
    install(monkeypatch, create=lambda **kw: reply_with())
    with model_cap.model_slot(model_cap.CallOrigin.BATCH, timeout=180):
        for origin in (
            model_cap.CallOrigin.BATCH,
            model_cap.CallOrigin.CARD_GENERATION,
            model_cap.CallOrigin.GUIDELINE_TEST,
        ):
            with pytest.raises(ModelBusy):
                QwenAdapter(origin).complete([], {})
        assert QwenAdapter(model_cap.CallOrigin.LIVE).complete([], {}).content
