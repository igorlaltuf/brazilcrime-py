import logging
import os

import pytest


def pytest_collection_modifyitems(config, items):
    """Testes "online" precisam da base completa: rodam só com
    BRAZILCRIME_TESTES_ONLINE=1 (o CI define)."""
    if os.environ.get("BRAZILCRIME_TESTES_ONLINE") == "1":
        return
    pular = pytest.mark.skip(reason="defina BRAZILCRIME_TESTES_ONLINE=1")
    for item in items:
        if "online" in item.keywords:
            item.add_marker(pular)


@pytest.fixture(autouse=True)
def mensagens_no_caplog():
    """Deixa as mensagens do pacote chegarem ao caplog."""
    log = logging.getLogger("brazilcrime")
    log.propagate = True
    yield
    log.propagate = False
