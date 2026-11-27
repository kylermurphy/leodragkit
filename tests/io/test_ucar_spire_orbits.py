"""Tests for UCAR's Spire orbit archives (task I5): where they live and downloading them (component 3);
reading and loading them (component 4).

Archives are built by the tests, laid out as UCAR's are (one SP3 member per satellite per hour); UCAR's and
Spire's own files are not committed. The downloader is replaced by a fake, except in the one network test.

Run: ``pytest tests/io/test_ucar_spire_orbits.py`` (add ``-m network`` for the real download).
"""

import io
import tarfile
import warnings
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import numpy as np
import pytest
import requests

from leodragkit.io import ucar_spire_orbits
from leodragkit.io.merging import RecordsMergedWarning
from leodragkit.io.ucar_spire_orbits import (
    UcarArchiveMissingError,
    UcarDaysMissingWarning,
    download_ucar_spire_orbit_archive,
    load_ucar_spire_orbits,
    local_path_for_ucar_spire_orbit_archive,
    read_ucar_spire_orbit_file,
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


# --- reading and loading (component 4) -----------------------------------------------------------------

# The header of a UCAR leoOrb member after line 1, as UCAR writes it (one satellite, "L99"; GPS time).
UCAR_HEADER_AFTER_LINE_1 = [
    "## 2313 426979.00000000    60.00000000 60439 0.9418865740736",
    "+    1   L99  0  0  0  0  0  0  0  0  0  0  0  0  0  0  0  0",
    "+          0  0  0  0  0  0  0  0  0  0  0  0  0  0  0  0  0",
    "++         0  0  0  0  0  0  0  0  0  0  0  0  0  0  0  0  0",
    "%c    cc GPS ccc cccc cccc cccc cccc ccccc ccccc ccccc ccccc",
    "%c cc cc ccc ccc cccc cccc cccc cccc ccccc ccccc ccccc ccccc",
    "%f 00.0000000 00.000000000 00.00000000000 00.000000000000000",
    "%i 0000 0000 0000 0000 000000 000000 000000 000000 000000000",
    "/*",
]
DAY_BEFORE, DAY_AFTER = date(2024, 5, 9), date(2024, 5, 11)
SPAN_START, SPAN_END = datetime(2024, 5, 10, tzinfo=UTC), datetime(2024, 5, 11, tzinfo=UTC)


def sp3_time(moment: datetime) -> str:
    """Year to seconds, laid out as on SP3 line 1 and epoch lines."""
    date_part = f"{moment:%Y} {moment.month:2d} {moment.day:2d}"
    return f"{date_part} {moment.hour:2d} {moment.minute:2d} {moment.second:11.8f}"


def fit_text(first_gps: datetime, epoch_count: int, x_km: float) -> str:
    """A UCAR-like SP3 member: epoch_count epochs every 60 s from first_gps (GPS time), satellite L99.

    x_km is the same at every epoch of a fit, so a merged value shows which fit it came from.
    """
    lines = [f"#cV{sp3_time(first_gps)}{epoch_count:>8}       IGS08 FIT UCAR", *UCAR_HEADER_AFTER_LINE_1]
    for index in range(epoch_count):
        moment = first_gps + timedelta(seconds=60 * index)
        lines += [
            f"*  {sp3_time(moment)}",
            f"PL99{x_km:14.6f}{index * 460.0:14.6f}{0.0:14.6f}{999999.999999:14.6f}",
            f"VL99{0.0:14.6f}{76000.0:14.6f}{0.0:14.6f}{999999.999999:14.6f}",
        ]
    return "\n".join([*lines, "EOF"]) + "\n"


def archive_bytes_for(day: date, fits: list[tuple]) -> bytes:
    """A daily archive of fits (satellite, hour, first GPS epoch, epoch count, x in km), UCAR's names."""
    return archive_bytes(
        {
            f"leoOrb_{day:%Y}.{day:%j}.{satellite}.{hour:02d}_0001.0001_sp3": fit_text(first_gps, count, x_km)
            for satellite, hour, first_gps, count, x_km in fits
        }
    )


# Fits on offset grids (:44 and :20 s past the minute), crossing midnight into the neighbouring days.
FITS_BY_DAY = {
    DAY_BEFORE: [("169", 23, datetime(2024, 5, 9, 22, 58, 44), 109, 6670.000)],  # to 00:46:44 on the 10th
    DAY: [
        ("169", 0, datetime(2024, 5, 9, 23, 58, 20), 121, 6670.001),  # to 01:58:20
        ("169", 12, datetime(2024, 5, 10, 11, 0, 44), 121, 6670.002),
        ("169", 23, datetime(2024, 5, 10, 22, 58, 44), 121, 6670.003),  # to 00:58:44 on the 11th
        ("166", 12, datetime(2024, 5, 10, 11, 0, 0), 61, 6680.000),
    ],
    DAY_AFTER: [("169", 0, datetime(2024, 5, 10, 23, 30, 20), 121, 6670.004)],
}


def write_archives(data_directory: Path, days) -> None:
    """Write the test archives of the given days where load_ucar_spire_orbits looks for them."""
    for day in days:
        path = local_path_for_ucar_spire_orbit_archive(data_directory, day)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(archive_bytes_for(day, FITS_BY_DAY[day]))


def load_quietly(*arguments, **options):
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RecordsMergedWarning)
        return load_ucar_spire_orbits(*arguments, **options)


def test_an_archive_gives_one_states_per_fit_labelled_with_the_satellite_number(tmp_path, leap_second_kernel):
    write_archives(tmp_path, [DAY])
    archive_path = local_path_for_ucar_spire_orbit_archive(tmp_path, DAY)
    fits = read_ucar_spire_orbit_file(archive_path, leap_second_kernel)
    assert [fit.satellite_id for fit in fits] == ["169", "169", "169", "166"]  # not the file's "L99"
    assert [len(fit) for fit in fits] == [121, 121, 121, 61]
    assert {(fit.frame, fit.frames_as_written) for fit in fits} == {("ITRF", ("IGS08",))}
    assert {fit.input_records[0].path.name for fit in fits} == {"leoOrb_nrt_2024_131.tar.gz"}
    np.testing.assert_allclose(fits[0].velocities_m_per_s[0], [0.0, 7600.0, 0.0])  # 76000 dm/s


def test_an_archive_can_be_read_for_one_satellite(tmp_path, leap_second_kernel):
    write_archives(tmp_path, [DAY])
    archive_path = local_path_for_ucar_spire_orbit_archive(tmp_path, DAY)
    assert [
        fit.satellite_id for fit in read_ucar_spire_orbit_file(archive_path, leap_second_kernel, "166")
    ] == ["166"]
    assert read_ucar_spire_orbit_file(archive_path, leap_second_kernel, "200") == []  # not in this archive


def test_an_unexpected_member_or_a_corrupt_archive_raises(tmp_path, leap_second_kernel):
    odd = tmp_path / "leoOrb_nrt_2024_131.tar.gz"
    odd.write_bytes(archive_bytes({"readme.txt": "not an orbit"}))
    with pytest.raises(ValueError, match="leoOrb_nrt_2024_131.tar.gz: unexpected member 'readme.txt'"):
        read_ucar_spire_orbit_file(odd, leap_second_kernel)
    corrupt = tmp_path / "corrupt" / "leoOrb_nrt_2024_131.tar.gz"
    corrupt.parent.mkdir()
    corrupt.write_bytes(archive_bytes_for(DAY, FITS_BY_DAY[DAY])[:-8] + b"\0\0\0\0" + b"\0\0\0\0")
    with pytest.raises(ValueError, match="corrupt.*download it again"):
        read_ucar_spire_orbit_file(corrupt, leap_second_kernel)


def test_a_day_of_one_satellite_is_merged_cut_to_the_span_and_records_each_archive_once(
    tmp_path, leap_second_kernel
):
    write_archives(tmp_path, [DAY_BEFORE, DAY, DAY_AFTER])
    states_by_satellite = load_quietly(tmp_path, SPAN_START, SPAN_END, leap_second_kernel, satellite_id="169")
    states = states_by_satellite["169"]
    assert list(states_by_satellite) == ["169"]
    assert states.epochs.utc[0] >= np.datetime64("2024-05-10T00:00")
    assert states.epochs.utc[-1] < np.datetime64("2024-05-11T00:00")
    # After midnight the day before's fit (:44 s) gives way to the day's fit 00 (:20 s) once: no interleaving.
    first_hour = states.epochs.gps[states.epochs.gps < np.datetime64("2024-05-10T01:00")]
    seconds_past_minute = (first_hour.astype("datetime64[s]").astype(int) % 60).tolist()
    runs = [
        second
        for index, second in enumerate(seconds_past_minute)
        if index == 0 or second != seconds_past_minute[index - 1]
    ]
    assert runs == [44, 20]
    names = [record.path.name for record in states.input_records]
    assert names == ["leoOrb_nrt_2024_130.tar.gz", "leoOrb_nrt_2024_131.tar.gz", "leoOrb_nrt_2024_132.tar.gz"]


def test_every_satellite_is_loaded_when_none_is_named(tmp_path, leap_second_kernel):
    write_archives(tmp_path, [DAY_BEFORE, DAY, DAY_AFTER])
    states_by_satellite = load_quietly(tmp_path, SPAN_START, SPAN_END, leap_second_kernel)
    assert list(states_by_satellite) == ["166", "169"] and len(states_by_satellite["166"]) == 61


def test_a_missing_neighbouring_day_is_skipped(tmp_path, leap_second_kernel):
    write_archives(tmp_path, [DAY])  # no archive for the 9th or the 11th
    states = load_quietly(tmp_path, SPAN_START, SPAN_END, leap_second_kernel, satellite_id="169")["169"]
    assert [record.path.name for record in states.input_records] == ["leoOrb_nrt_2024_131.tar.gz"]


def test_a_missing_day_of_the_span_raises_unless_allowed(tmp_path, leap_second_kernel):
    write_archives(tmp_path, [DAY_BEFORE, DAY])  # the span below needs the 10th and the 11th
    two_days_end = SPAN_END + timedelta(days=1)
    with pytest.raises(
        FileNotFoundError, match="2024-05-11 .* not in the data directory.*allow_download=True"
    ):
        load_quietly(tmp_path, SPAN_START, two_days_end, leap_second_kernel)
    with pytest.warns(UcarDaysMissingWarning, match="No UCAR orbit archive for 2024-05-11"):
        states_by_satellite = load_quietly(
            tmp_path, SPAN_START, two_days_end, leap_second_kernel, allow_missing_days=True
        )
    assert list(states_by_satellite) == ["166", "169"]


def test_missing_archives_are_downloaded_when_allowed_and_days_ucar_lacks_are_skipped(
    tmp_path, leap_second_kernel, monkeypatch
):
    served = {
        day: archive_bytes_for(day, FITS_BY_DAY[day]) for day in (DAY_BEFORE, DAY)
    }  # UCAR lacks the 11th

    def download(url: str, target_path: Path) -> Path:
        day = next((day for day in served if url.endswith(f"leoOrb_nrt_{day:%Y}_{day:%j}.tar.gz")), None)
        if day is None:
            return failing_downloader(404)(url, target_path)
        return fake_downloader(served[day], [])(url, target_path)

    monkeypatch.setattr(ucar_spire_orbits, "download_file", download)
    states = load_quietly(
        tmp_path, SPAN_START, SPAN_END, leap_second_kernel, satellite_id="169", allow_download=True
    )
    assert [record.path.name for record in states["169"].input_records] == [
        "leoOrb_nrt_2024_130.tar.gz",
        "leoOrb_nrt_2024_131.tar.gz",
    ]


@pytest.mark.parametrize(
    ("start_utc", "end_utc", "satellite_id", "message"),
    [
        (datetime(2024, 5, 10), SPAN_END, None, "start_utc must be a timezone-aware UTC datetime"),
        (SPAN_END, SPAN_START, None, "must be before end_utc"),
        (SPAN_START, SPAN_END, "FM169", "three-digit number"),
        (SPAN_START, SPAN_END, "200", "no orbit for satellite '200'"),
    ],
)
def test_bad_requests_raise_naming_the_problem(
    tmp_path, leap_second_kernel, start_utc, end_utc, satellite_id, message
):
    write_archives(tmp_path, [DAY_BEFORE, DAY, DAY_AFTER])
    with pytest.raises(ValueError, match=message):
        load_quietly(tmp_path, start_utc, end_utc, leap_second_kernel, satellite_id=satellite_id)


@pytest.mark.network
def test_a_real_day_of_one_satellite_loads_one_epoch_a_minute(tmp_path, leap_second_kernel):
    states = load_quietly(
        tmp_path, SPAN_START, SPAN_END, leap_second_kernel, satellite_id="169", allow_download=True
    )
    assert 1400 < len(states["169"]) <= 1440  # FM169 on 2024-05-10: 1440 epochs, every 60 s


def test_a_non_ascii_byte_drops_its_record_and_names_the_member(tmp_path, leap_second_kernel):
    # Decoded with replacement, as io/text_files.py does: the parser rejects that record and the warning names
    # the member, instead of a bare UnicodeDecodeError that names neither the archive nor the member.
    from leodragkit.io.sp3_files import Sp3RecordsDroppedWarning

    name = f"leoOrb_{DAY:%Y}.{DAY:%j}.169.12_0001.0001_sp3"
    text = fit_text(datetime(2024, 5, 10, 11, 0, 44), 3, 6670.0).encode("ascii")
    second_position = text.index(b"PL99", text.index(b"PL99") + 1)
    text = text[: second_position + 8] + b"\xe9" + text[second_position + 9 :]  # one byte of the 2nd P line
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        info = tarfile.TarInfo(name)
        info.size = len(text)
        archive.addfile(info, io.BytesIO(text))
    archive_path = tmp_path / "leoOrb_nrt_2024_131.tar.gz"
    archive_path.write_bytes(buffer.getvalue())
    with pytest.warns(Sp3RecordsDroppedWarning, match=name):
        (fit,) = read_ucar_spire_orbit_file(archive_path, leap_second_kernel)
    assert len(fit) == 2


def test_a_member_named_for_another_day_than_its_archive_raises(tmp_path, leap_second_kernel):
    # A 2024-05-10 archive (day 131) holding a member named for day 130: a misfiled or renamed archive.
    archive_path = local_path_for_ucar_spire_orbit_archive(tmp_path, DAY)
    archive_path.parent.mkdir(parents=True)
    member = "leoOrb_2024.130.169.12_0001.0001_sp3"
    archive_path.write_bytes(archive_bytes({member: fit_text(datetime(2024, 5, 9, 11, 0, 44), 3, 6670.0)}))
    with pytest.raises(
        ValueError,
        match="'leoOrb_2024.130.169.12_0001.0001_sp3' is named for day 2024.130, not the archive's 2024.131",
    ):
        read_ucar_spire_orbit_file(archive_path, leap_second_kernel)


def test_an_archive_not_named_as_ucar_names_them_raises(tmp_path, leap_second_kernel):
    renamed = tmp_path / "orbits_may_10.tar.gz"
    renamed.write_bytes(archive_bytes_for(DAY, FITS_BY_DAY[DAY]))
    with pytest.raises(ValueError, match="orbits_may_10.tar.gz is not named as UCAR names"):
        read_ucar_spire_orbit_file(renamed, leap_second_kernel)
