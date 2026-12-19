import uuid

import pytest

from app.tracker import instance


@pytest.fixture(autouse=True)
def instance_names(monkeypatch):
    """Unique names, so that tests neither see nor stop a program that really runs."""
    kinds = ("Run", "Stop", "Dashboard")
    names = [rf"Local\ScreenTimeTrackerTest.{kind}.{uuid.uuid4()}" for kind in kinds]
    monkeypatch.setattr(instance, "MUTEX_NAME", names[0])
    monkeypatch.setattr(instance, "STOP_EVENT_NAME", names[1])
    monkeypatch.setattr(instance, "DASHBOARD_MUTEX_NAME", names[2])
    return names
