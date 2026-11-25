"""Tests for UCAR's Spire orbit archives (task I5): where they live, and downloading them (component 3).

Archives are built by the tests, laid out as UCAR's are (one SP3 member per satellite per hour); UCAR's and
Spire's own files are not committed. The downloader is replaced by a fake, except in the one network test.

Run: ``pytest tests/io/test_ucar_spire_orbits.py`` (add ``-m network`` for the real download).
"""

import io
import tarfile
from datetime import date
from pathlib import Path

import pytest
import requests

from leodragkit.io import ucar_spire_orbits
from leodragkit.io.ucar_spire_orbits import (
    UcarArchiveMissingError,
    download_ucar_spire_orbit_archive,
    local_path_for_ucar_spire_orbit_archive,
)

DAY = date(2024, 5, 10)  # day of the year 131


def archive_bytes(members: dict[str, str]) -> bytes:
    """A .tar.gz holding the given members (name: text), as UCAR's archives do."""
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        for name, text in members.items():
            content = text.encode("ascii")
            info = tarfile.TarInfo(name)
            info.size = len(content)
            archive.addfile(info, io.BytesIO(content))
    return buffer.getvalue()


VALID_ARCHIVE = archive_bytes({"leoOrb_2024.131.169.12_0001.0001_sp3": "#cV2024  5 10 11 12 43.00000000\n"})


def fake_downloader(content: bytes, calls: list):
    """A download_file stand-in that writes `content` to the target and records the URL."""

    def download(url: str, target_path: Path) -> Path:
        calls.append(url)
        target_path.parent.mkdir(parents=True, exist_ok=True)
        target_path.write_bytes(content)
        return target_path

    return download


def failing_downloader(status_code: int):
    """A download_file stand-in that fails as the server would, with an HTTP status."""

    def download(url: str, target_path: Path) -> Path:
        response = requests.Response()
        response.status_code = status_code
        raise requests.HTTPError(f"{status_code} for {url}", response=response)

    return download


def test_an_archive_lives_in_its_years_folder_under_ucars_name():
    path = local_path_for_ucar_spire_orbit_archive(Path("/data/ucar"), DAY)
    assert path == Path("/data/ucar/leoOrb/2024/leoOrb_nrt_2024_131.tar.gz")
    assert local_path_for_ucar_spire_orbit_archive(Path("/data/ucar"), date(2021, 1, 1)).name == (
        "leoOrb_nrt_2021_001.tar.gz"  # the day of the year has three digits
    )


def test_an_archive_on_disk_is_returned_without_contacting_ucar(tmp_path, monkeypatch):
    archive_path = local_path_for_ucar_spire_orbit_archive(tmp_path, DAY)
    archive_path.parent.mkdir(parents=True)
    archive_path.write_bytes(VALID_ARCHIVE)
    monkeypatch.setattr(ucar_spire_orbits, "download_file", failing_downloader(500))  # would raise if called
    assert download_ucar_spire_orbit_archive(DAY, tmp_path) == archive_path


def test_a_downloaded_archive_is_checked_and_kept(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(ucar_spire_orbits, "download_file", fake_downloader(VALID_ARCHIVE, calls))
    archive_path = download_ucar_spire_orbit_archive(DAY, tmp_path)
    assert archive_path.read_bytes() == VALID_ARCHIVE
    assert calls == [
        "https://data.cosmic.ucar.edu/gnss-ro/spire/noaa/nrt/level1b/2024/131/leoOrb_nrt_2024_131.tar.gz"
    ]


@pytest.mark.parametrize(
    "broken",
    [
        VALID_ARCHIVE[: len(VALID_ARCHIVE) // 2],  # cut short
        VALID_ARCHIVE[:-8] + b"\0\0\0\0" + VALID_ARCHIVE[-4:],  # CRC-32 in the trailer does not match
        b"<html>502 Bad Gateway</html>",  # not gzip at all
    ],
    ids=["truncated", "wrong CRC", "not gzip"],
)
def test_a_corrupt_download_is_deleted_and_raises(tmp_path, monkeypatch, broken):
    monkeypatch.setattr(ucar_spire_orbits, "download_file", fake_downloader(broken, []))
    with pytest.raises(ValueError, match="2024-05-10 .* is corrupt .* it was deleted"):
        download_ucar_spire_orbit_archive(DAY, tmp_path)
    assert not local_path_for_ucar_spire_orbit_archive(tmp_path, DAY).exists()


def test_a_day_ucar_does_not_have_raises_ucar_archive_missing(tmp_path, monkeypatch):
    monkeypatch.setattr(ucar_spire_orbits, "download_file", failing_downloader(404))
    with pytest.raises(UcarArchiveMissingError, match="no Spire orbit archive for 2024-05-10"):
        download_ucar_spire_orbit_archive(DAY, tmp_path)


def test_other_server_errors_are_raised_as_they_are(tmp_path, monkeypatch):
    monkeypatch.setattr(ucar_spire_orbits, "download_file", failing_downloader(503))
    with pytest.raises(requests.HTTPError, match="503"):
        download_ucar_spire_orbit_archive(DAY, tmp_path)


@pytest.mark.network
def test_a_real_day_downloads_and_holds_one_sp3_file_per_satellite_per_hour(tmp_path):
    archive_path = download_ucar_spire_orbit_archive(DAY, tmp_path)  # about 1.5 MB
    with tarfile.open(archive_path, mode="r:gz") as archive:
        names = archive.getnames()
    assert len(names) > 100 and all(name.startswith("leoOrb_2024.131.") for name in names)
