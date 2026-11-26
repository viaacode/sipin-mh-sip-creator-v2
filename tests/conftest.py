import pytest
import shutil
from pathlib import Path


def pytest_addoption(parser: pytest.Parser):
    parser.addoption(
        "--clear",
        action="store_true",
    )
    parser.addoption(
        "--snapshot-update",
        action="store_true",
        help="Rewrite tests/v2_1/snapshots from the creator's current output.",
    )


@pytest.fixture(scope="session", autouse=True)
def clear_output(request):
    should_clear = request.config.getoption("--clear")
    path = Path("tests/output")
    if should_clear and path.exists():
        shutil.rmtree("tests/output")
        Path("tests/output").mkdir()
