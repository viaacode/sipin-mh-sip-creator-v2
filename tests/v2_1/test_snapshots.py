"""
Snapshot tests: the MediaHaven SIP the creator writes for every SIP example.

Each example has a folder in tests/v2_1/snapshots holding either the MediaHaven
METS (mets.xml) and the list of files in the MediaHaven SIP (files.txt), or,
when the creator rejects the example, the error it raised (error.txt).

When a change alters the output on purpose, rewrite the snapshots and review
their diff:

    pytest tests/v2_1/test_snapshots.py --snapshot-update
"""

from datetime import datetime
from pathlib import Path

import pytest

import sippy
from app.utils import get_mediahaven_sip_writer
from transformator.v2_1 import transform


EXAMPLES = Path("tests/sip-examples/2.1")
SNAPSHOTS = Path(__file__).parent / "snapshots"

PID = "snapshot01"
CREATEDATE = datetime(2025, 1, 1, 12, 0, 0)

examples = sorted(path.name for path in EXAMPLES.iterdir() if path.is_dir())


class FrozenDatetime(datetime):
    @classmethod
    def now(cls, tz=None):
        return CREATEDATE


@pytest.fixture(autouse=True)
def deterministic(monkeypatch):
    monkeypatch.setattr("app.v2_1.creator.datetime", FrozenDatetime)


@pytest.fixture
def config(tmp_path: Path):
    return {
        "aip_folder": f"{tmp_path}/",
        "mh_sidecar_version": "25.1",
        "storage": {
            "default_archive_location": "Disk",
            "tape_content_partners": "",
            "disk_content_partners": "",
        },
    }


def create_snapshot(example: str, config: dict) -> dict[str, str]:
    sip_path = next((EXAMPLES / example).iterdir())
    try:
        sip = sippy.SIP.deserialize(transform.transform_sip(sip_path))
        write_mediahaven_sip = get_mediahaven_sip_writer(sip)
        mh_sip = write_mediahaven_sip(sip, config, PID)
    except Exception as error:
        message = str(error).replace(str(Path.cwd()), ".")
        return {"error.txt": f"{type(error).__name__}: {message}\n"}

    files = sorted(
        path.relative_to(mh_sip.path).as_posix()
        for path in mh_sip.path.rglob("*")
        if path.is_file()
    )
    return {
        "mets.xml": mh_sip.mets_xml.rstrip("\n") + "\n",
        "files.txt": "".join(f"{file}\n" for file in files),
    }


@pytest.mark.parametrize("example", examples)
def test_snapshot(example: str, config: dict, request: pytest.FixtureRequest):
    actual = create_snapshot(example, config)
    folder = SNAPSHOTS / example

    if request.config.getoption("--snapshot-update"):
        for stale in folder.glob("*"):
            if stale.name not in actual:
                stale.unlink()
        folder.mkdir(parents=True, exist_ok=True)
        for name, content in actual.items():
            (folder / name).write_text(content)
        return

    assert folder.is_dir(), f"No snapshot for {example}: run with --snapshot-update"
    expected = {path.name: path.read_text() for path in folder.iterdir()}
    assert actual.keys() == expected.keys()
    for name in actual:
        assert actual[name] == expected[name], f"{example}/{name} differs"
