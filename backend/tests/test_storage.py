from pathlib import Path

import pytest

from app.core import storage


@pytest.fixture()
def storage_dir(tmp_path: Path, monkeypatch):
    monkeypatch.setattr(storage.settings, "STORAGE_DIR", str(tmp_path / "storage"))
    return tmp_path / "storage"


def test_upload_does_not_escape_the_storage_directory(storage_dir: Path):
    with pytest.raises(ValueError):
        storage.save_file("../../escape.txt", b"data")

    stored = storage.save_file("My CV (2026).pdf", b"data")
    resolved = Path(storage.get_file_path(stored))
    assert storage_dir.resolve() in resolved.parents
    assert resolved.read_bytes() == b"data"


def test_same_name_never_overwrites(storage_dir: Path):
    first = storage.save_file("CV.pdf", b"one")
    second = storage.save_file("CV.pdf", b"two")
    assert first != second
    assert Path(storage.get_file_path(first)).read_bytes() == b"one"
    assert Path(storage.get_file_path(second)).read_bytes() == b"two"


def test_invalid_paths_are_rejected(storage_dir: Path):
    with pytest.raises(ValueError):
        storage.get_file_path("../outside.txt")
    with pytest.raises(ValueError):
        storage.save_file("C:/Windows/system32/evil.dll", b"data")


def test_nested_folder_is_kept(storage_dir: Path):
    stored = storage.save_file("certifications/diploma.pdf", b"pdf")
    assert stored.startswith("certifications/")
    assert Path(storage.get_file_path(stored)).exists()
