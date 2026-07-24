import sys

import pytest

from nosql_trace.errors import ConfigurationError

_SDK_MODULES = ("openai", "anthropic", "langchain_core", "crewai", "agno", "llama_index", "pydantic_ai")


def test_importing_base_package_does_not_import_any_sdk():
    for module_name in _SDK_MODULES:
        assert module_name not in sys.modules, f"{module_name} should not be imported by the base package"


def test_importing_openai_integration_without_extra_raises_configuration_error():
    sys.modules.pop("openai", None)
    sys.modules.pop("nosql_trace.integrations.openai", None)
    with pytest.raises(ConfigurationError, match=r"pip install nosql_trace\[openai\]"):
        import nosql_trace.integrations.openai  # noqa: F401
    sys.modules.pop("nosql_trace.integrations.openai", None)


def test_importing_anthropic_integration_without_extra_raises_configuration_error():
    sys.modules.pop("anthropic", None)
    sys.modules.pop("nosql_trace.integrations.anthropic", None)
    with pytest.raises(ConfigurationError, match=r"pip install nosql_trace\[anthropic\]"):
        import nosql_trace.integrations.anthropic  # noqa: F401
    sys.modules.pop("nosql_trace.integrations.anthropic", None)
