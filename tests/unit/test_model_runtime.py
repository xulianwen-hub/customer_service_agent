import pytest
from langchain_core.messages import HumanMessage

from app.agent.model import (
    ModelNotConfiguredError,
    UnavailableChatModel,
    make_model,
    make_runtime_model,
)
from app.api.service import safe_error
from app.core.config import settings


def test_runtime_model_falls_back_when_the_api_key_is_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "deepseek_api_key", "")

    model = make_runtime_model(streaming=True)

    assert isinstance(model, UnavailableChatModel)
    bound = model.bind_tools([])
    with pytest.raises(ModelNotConfiguredError):
        bound.invoke([HumanMessage(content="你好")])
    with pytest.raises(ModelNotConfiguredError):
        make_model()


def test_missing_model_credentials_map_to_a_safe_503() -> None:
    mapped = safe_error(ModelNotConfiguredError("secret provider details"))

    assert mapped.code == "model_unavailable"
    assert mapped.status_code == 503
    assert "secret provider details" not in mapped.message
