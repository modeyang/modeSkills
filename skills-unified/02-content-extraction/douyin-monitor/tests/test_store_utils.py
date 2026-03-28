import json

from scripts.store_utils import read_json


def test_read_json_recovers_invalid_utf8(tmp_path):
    file_path = tmp_path / "broken.json"
    file_path.write_bytes(b"\xff\xfe\xfa")

    data = read_json(file_path, {"status": "default"})

    assert data == {"status": "default"}
    assert json.loads(file_path.read_text(encoding="utf-8")) == {"status": "default"}
    backups = list(tmp_path.glob("broken.json.corrupt.*"))
    assert len(backups) == 1
    assert backups[0].read_bytes() == b"\xff\xfe\xfa"
