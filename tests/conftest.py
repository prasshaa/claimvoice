import pytest


@pytest.fixture(autouse=True)
def _ai_health_reset():
    """Each test starts with a healthy AI path (a failure in one test must not put the next one in cool-down)."""
    from app import llm
    llm.HEALTH["down_until"] = 0
    yield
    llm.HEALTH["down_until"] = 0
