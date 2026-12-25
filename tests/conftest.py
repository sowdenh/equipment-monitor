import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")  # test windows without a screen

from PySide6.QtWidgets import QApplication  # noqa: E402

from equipment.server import EquipmentServer  # noqa: E402
from equipment.unit import SensorUnit  # noqa: E402


@pytest.fixture(scope="session")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def equipment(app):
    server = EquipmentServer(SensorUnit(seed=1))
    yield server
    server.close()
