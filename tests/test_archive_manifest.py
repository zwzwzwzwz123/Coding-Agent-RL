import hashlib
import io
import sys
import tarfile
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import archive_manifest as archive


def test_skip_transfer_files_and_exclude_local_cache(tmp_path, monkeypatch):
    monkeypatch.setattr(archive, "ROOT", tmp_path)
    names = ["tmp/model-parts-20261215/block", "tmp/model-chunks-1215/prefix",
             "tmp/model-recovery-20261215/a.part", "models/Qwen3.5-4B/a.safetensors"]
    for name in names:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"test placeholder")
    monkeypatch.setattr(archive, "sha256_file", lambda path: pytest.fail(str(path)))
    files = archive.inventory_workspace()
    assert len(files) == len(names) and all(row["sha256"] is None for row in files)
    assert archive.portable_files(files + [{"path": ".venv/a"}, {"path": ".pytest_cache/v"}]) == [
        row for row in files if row["path"].startswith("models/")
    ]


def test_exclusive_write_preserves_previous_record(tmp_path):
    dest = tmp_path / "archive.json"
    archive.write_exclusive(dest, {"version": 1})
    with pytest.raises(FileExistsError):
        archive.write_exclusive(dest, {"version": 2})
    assert archive.load_json(dest) == {"version": 1}


def test_venv_rejects_bad_hash_and_link_without_extracting(tmp_path, monkeypatch):
    monkeypatch.setattr(archive, "ROOT", tmp_path)
    path = tmp_path / "artifacts/cloud-recovery-20261215/venv.tar.gz"
    path.parent.mkdir(parents=True)
    with tarfile.open(path, "w:gz") as tar:
        member = tarfile.TarInfo("venv/file")
        member.size = 1
        tar.addfile(member, io.BytesIO(b"a"))
        link = tarfile.TarInfo("venv/link")
        link.type = tarfile.SYMTYPE
        link.linkname = "file"
        tar.addfile(link)
    rows = [["venv/file", 1, "", None], ["venv/link", None, None, "other"]]
    with pytest.raises(ValueError, match="Digest mismatch"):
        archive.verify_venv(rows)
    rows[0][2] = hashlib.sha256(b"a").hexdigest()
    with pytest.raises(ValueError, match="Link mismatch"):
        archive.verify_venv(rows)
    rows[1][3] = "file"
    assert archive.verify_venv(rows)["status"] == "incomplete"
    assert not (tmp_path / "venv").exists()
