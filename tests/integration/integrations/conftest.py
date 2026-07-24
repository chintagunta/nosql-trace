import sys
import types

import pytest


@pytest.fixture
def fake_sdk(monkeypatch):
    """Installs a blank fake module under sys.modules so
    integrations._common.require_extra()'s import succeeds without needing
    the real (heavy, fast-moving) third-party SDK installed. Removes the
    fake and any nosql_trace.integrations.* submodule imported during the
    test on teardown, so each test (including the "missing extra" test)
    sees a clean, order-independent import state."""
    installed = []

    def install(module_name: str) -> types.ModuleType:
        fake = types.ModuleType(module_name)
        monkeypatch.setitem(sys.modules, module_name, fake)
        installed.append(module_name)
        return fake

    yield install

    for module_name in installed:
        sys.modules.pop(module_name, None)
    for name in list(sys.modules):
        if name.startswith("nosql_trace.integrations.") and not name.endswith("_common"):
            sys.modules.pop(name, None)
