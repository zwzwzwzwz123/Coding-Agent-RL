import sys
import io
import tarfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import next_dep_repair as repair


def test_verify_pin_selects_the_unique_requirements_file(tmp_path, monkeypatch):
    archive_root = tmp_path / "archives"
    archive_root.mkdir()
    archive = archive_root / "task.tar.gz"
    with tarfile.open(archive, "w:gz") as tf:
        for name, contents in (
            ("repo/requirements.txt", b"alpha==1\n"),
            ("repo/examples/requirements.txt", b"beta==2\n"),
        ):
            source = tmp_path / name.replace("/", "_")
            source.write_bytes(contents)
            tf.add(source, arcname=name)
    monkeypatch.setattr(repair, "ARCHIVES", archive_root)
    result = repair.verify_pin({"task": "task", "file": "requirements.txt", "line": "beta==2"})
    assert result["archive_path"] == "repo/examples/requirements.txt"


def test_verify_pin_rejects_ambiguous_duplicate_pins(tmp_path, monkeypatch):
    archive_root = tmp_path / "archives"
    archive_root.mkdir()
    archive = archive_root / "task.tar.gz"
    with tarfile.open(archive, "w:gz") as tf:
        for index in range(2):
            source = tmp_path / f"requirements-{index}.txt"
            source.write_text("alpha==1\n", encoding="utf8")
            tf.add(source, arcname=f"repo/{index}/requirements.txt")
    monkeypatch.setattr(repair, "ARCHIVES", archive_root)
    try:
        repair.verify_pin({"task": "task", "file": "requirements.txt", "line": "alpha==1"})
    except RuntimeError as exc:
        assert "found 2" in str(exc)
    else:
        raise AssertionError("ambiguous dependency source was accepted")


def test_qualification_signature_ignores_timing_and_log_hashes():
    first = {
        "id": "task",
        "commit": "abc",
        "eligible": True,
        "checks": [{"phase": "base", "rc": 1, "fixed": 0, "f2p": 1,
                    "stable": 2, "p2p": 2, "missing": [], "solved": False,
                    "results": {"a": "FAILED", "b": "PASSED"},
                    "duration": 0.5, "log_sha256": "one"}],
    }
    second = {**first, "checks": [{**first["checks"][0], "duration": 0.8, "log_sha256": "two"}]}
    assert repair.qualification_signature(first) == repair.qualification_signature(second)
    second["checks"][0]["results"] = {"a": "FAILED", "b": "FAILED"}
    assert repair.qualification_signature(first) != repair.qualification_signature(second)


def test_derived_dependency_pin_must_satisfy_declared_parent_constraint(tmp_path):
    dependency = {
        "spec": "humanfriendly==10.0", "derived_from": "coloredlogs==15.0.1",
        "constraint": "humanfriendly>=9.1",
    }
    assert repair.verify_derived_pin(dependency, {"coloredlogs==15.0.1"})["source_type"] == "pinned-transitive-constraint"
    dependency["spec"] = "humanfriendly==8.0"
    try:
        repair.verify_derived_pin(dependency, {"coloredlogs==15.0.1"})
    except RuntimeError as exc:
        assert "does not satisfy" in str(exc)
    else:
        raise AssertionError("an incompatible transitive dependency pin was accepted")


def test_derived_dependency_is_checked_against_parent_wheel_metadata(tmp_path):
    wheel = tmp_path / "coloredlogs-15.0.1-py3-none-any.whl"
    with zipfile.ZipFile(wheel, "w") as archive:
        archive.writestr("coloredlogs-15.0.1.dist-info/METADATA",
                         "Metadata-Version: 2.1\nName: coloredlogs\nVersion: 15.0.1\n"
                         "Requires-Dist: humanfriendly (>=9.1)\n")
    repair.verify_derived_metadata(wheel, {
        "spec": "humanfriendly==10.0", "derived_from": "coloredlogs==15.0.1",
        "constraint": "humanfriendly>=9.1",
    })
    try:
        repair.verify_derived_metadata(wheel, {
            "spec": "humanfriendly==8.0", "derived_from": "coloredlogs==15.0.1",
            "constraint": "humanfriendly>=9.1",
        })
    except RuntimeError as exc:
        assert "does not satisfy" in str(exc)
    else:
        raise AssertionError("wheel metadata mismatch was not rejected")


def test_replacing_package_removes_only_files_owned_by_that_distribution(tmp_path):
    site = tmp_path / "deps"
    attrs = site / "attrs"
    attrs.mkdir(parents=True)
    (attrs / "__init__.py").write_text("old = True\n", encoding="utf8")
    (site / "shared.py").write_text("shared = True\n", encoding="utf8")
    old_info = site / "attrs-24.2.0.dist-info"
    old_info.mkdir()
    (old_info / "METADATA").write_text("Metadata-Version: 2.1\nName: attrs\nVersion: 24.2.0\n", encoding="utf8")
    (old_info / "RECORD").write_text(
        "attrs/__init__.py,,\nshared.py,,\nattrs-24.2.0.dist-info/METADATA,,\n"
        "attrs-24.2.0.dist-info/RECORD,,\n", encoding="utf8")
    other_info = site / "otherpkg-1.0.dist-info"
    other_info.mkdir()
    (other_info / "METADATA").write_text("Metadata-Version: 2.1\nName: otherpkg\nVersion: 1.0\n", encoding="utf8")
    (other_info / "RECORD").write_text("shared.py,,\notherpkg-1.0.dist-info/METADATA,,\n"
                                        "otherpkg-1.0.dist-info/RECORD,,\n", encoding="utf8")

    repair.remove_existing_distributions(site, ["attrs==21.4.0"])
    assert not attrs.exists()
    assert not old_info.exists()
    assert (site / "shared.py").is_file()
    assert repair.installed_packages(site) == {"otherpkg": "1.0"}


def test_derived_dependency_can_be_verified_from_source_distribution_metadata(tmp_path):
    archive = tmp_path / "fire-0.4.0.tar.gz"
    payload = b"DEPENDENCIES = ['six', 'termcolor']\n"
    info = tarfile.TarInfo("fire-0.4.0/setup.py")
    info.size = len(payload)
    with tarfile.open(archive, "w:gz") as tar:
        tar.addfile(info, io.BytesIO(payload))
    repair.verify_derived_metadata(archive, {
        "spec": "termcolor==2.5.0", "derived_from": "fire==0.4.0", "constraint": "termcolor",
    })
