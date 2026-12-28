import importlib

import pytest

from app.core import config


def test_default_configuration(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("APP_NAME", raising=False)
    monkeypatch.delenv("DEBUG", raising=False)

    importlib.reload(config)

    assert config.APP_NAME == "Distributed Job Execution Engine"
    assert config.DEBUG is False


def test_environment_configuration(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("APP_NAME", "Test Engine")
    monkeypatch.setenv("DEBUG", "true")

    importlib.reload(config)

    assert config.APP_NAME == "Test Engine"
    assert config.DEBUG is True