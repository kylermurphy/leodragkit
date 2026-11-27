"""UCAR's near-real-time Spire orbits (leoOrb): daily archives on disk, downloaded when asked.

UCAR's COSMIC Data Analysis and Archive Center (CDAAC) publishes Spire's GNSS radio-occultation data bought by
NOAA, with one ``.tar.gz`` archive per product per day. Each leoOrb archive holds one SP3-c file per satellite
per hour: a ~2 h orbit fit by UCAR, every 60 s, in IGS08, on GPS time. Server:
``https://data.cosmic.ucar.edu/gnss-ro/spire/noaa/nrt/level1b/<YYYY>/<DDD>/``.

Archives are kept exactly as downloaded, at ``<data directory>/leoOrb/<YYYY>/leoOrb_nrt_<YYYY>_<DDD>.tar.gz``
(UCAR's file names, one folder per year), and read in memory, never unpacked. UCAR writes each day's archive
once, the day after, so an archive on disk is treated as complete: it is never fetched again. UCAR publishes
no checksums; each download, and each read, is checked with gzip's own CRC-32 and length.

Each member is named ``leoOrb_<YYYY>.<DDD>.<NNN>.<HH>_0001.0001_sp3``: NNN is the satellite's three-digit
number, used as its id (as in Spire's own SP3 files; UCAR's SP3 header says ``L99`` for every satellite), HH
the hour.
Hourly fits overlap, often on time grids offset by some seconds, and are merged by ``io/merging.py``.

Read first: ``load_ucar_spire_orbits``, then ``read_ucar_spire_orbit_file``,
``download_ucar_spire_orbit_archive`` and ``local_path_for_ucar_spire_orbit_archive``.
"""

import gzip
import re
import tarfile
import zlib
from collections import defaultdict
from dataclasses import replace
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import requests

from leodragkit.io.http_download import download_file
from leodragkit.io.merging import merge_satellite_states
from leodragkit.io.records import SatelliteStates, input_record_for
from leodragkit.io.repeated_warnings import warn_every_time
from leodragkit.io.sp3_files import read_sp3_lines
from leodragkit.time_scales import Epochs

UCAR_SPIRE_ORBIT_URL = "https://data.cosmic.ucar.edu/gnss-ro/spire/noaa/nrt/level1b"
ORBIT_PRODUCT = "leoOrb"
# leoOrb_2024.131.169.12_0001.0001_sp3: year, day of the year, satellite number, hour.
MEMBER_NAME_PATTERN = re.compile(
    r"^leoOrb_(?P<year>\d{4})\.(?P<day_of_year>\d{3})\.(?P<satellite_id>\d{3})\.(?P<hour>\d{2})_\d{4}\.\d{4}_sp3$"
)
SATELLITE_ID_PATTERN = re.compile(r"^\d{3}$")
# leoOrb_nrt_2024_131.tar.gz: year and day of the year of the archive.
ARCHIVE_NAME_PATTERN = re.compile(r"^leoOrb_nrt_(?P<year>\d{4})_(?P<day_of_year>\d{3})\.tar\.gz$")


class UcarDaysMissingWarning(UserWarning):
    """``load_ucar_spire_orbits`` with ``allow_missing_days`` left out days that have no archive.

    Shown every time. To make it an error: ``warnings.simplefilter("error", UcarDaysMissingWarning)``.
    """


class UcarArchiveMissingError(FileNotFoundError):
    """UCAR has no orbit archive for a day (HTTP 404): its record has gaps, e.g. 2021-01-16 to 2021-09-07."""


def load_ucar_spire_orbits(
    data_directory: Path,
    start_utc: datetime,
    end_utc: datetime,
    kernel,
    satellite_id: str | None = None,
    allow_download: bool = False,
    allow_missing_days: bool = False,
) -> dict[str, SatelliteStates]:
    """UCAR's orbits of one satellite, or of every satellite, from ``start_utc`` up to ``end_utc``, merged.

    Reads the archive of every UTC day the span touches, and of the day before and the day after when they
    are available, since fits there reach into the span (fit 00 of a day starts near 23:00 the day before).
    Each satellite's hourly fits are merged with ``merge_satellite_states`` (one ``RecordsMergedWarning`` per
    satellite) and cut to ``[start_utc, end_utc)``.

    Parameters
    ----------
    data_directory
        The UCAR data directory (``main_config.data_directories.ucar_spire``).
    start_utc, end_utc
        The span, as timezone-aware UTC datetimes; ``end_utc`` is not included.
    kernel
        The leap-second kernel (``leodragkit.io.spice_kernels.load_leap_second_kernel``), for ``Epochs``.
    satellite_id
        One satellite's three-digit number (``"169"``); None reads every satellite.
    allow_download
        Download archives missing from ``data_directory`` (``download_ucar_spire_orbit_archive``).
    allow_missing_days
        Continue when a day of the span has no archive (UCAR has gaps), with one ``UcarDaysMissingWarning``.

    Returns
    -------
    dict
        ``SatelliteStates`` by satellite id, sorted by id; satellites with no epoch in the span are left out.

    Raises
    ------
    ValueError
        For naive or non-UTC times, ``start_utc`` not before ``end_utc``, a satellite id that is not three
        digits, a requested satellite with no epoch in the span, or no orbit at all; and as
        ``read_ucar_spire_orbit_file``.
    FileNotFoundError
        If a day of the span has no archive and ``allow_missing_days`` is false, naming the days.

    Example::

        states_by_satellite = load_ucar_spire_orbits(
            main_config.data_directories.ucar_spire,
            datetime(2024, 5, 10, tzinfo=UTC), datetime(2024, 5, 11, tzinfo=UTC), kernel,
            satellite_id="169", allow_download=True,
        )
        states = states_by_satellite["169"]
    """
    # 1. Check the inputs at the boundary.
    for name, moment in (("start_utc", start_utc), ("end_utc", end_utc)):
        if moment.tzinfo is None or moment.utcoffset() != timedelta(0):
            raise ValueError(f"{name} must be a timezone-aware UTC datetime, got {moment!r}.")
    if start_utc >= end_utc:
        raise ValueError(f"start_utc ({start_utc}) must be before end_utc ({end_utc}).")
    _check_satellite_id(satellite_id)

    # 2. The archives: every day the span touches is required; the days either side are read if available.
    span_days = _days_between(start_utc.date(), (end_utc - timedelta(microseconds=1)).date())
    neighbour_days = [span_days[0] - timedelta(days=1), span_days[-1] + timedelta(days=1)]
    archive_paths = {
        day: _archive_for_day(day, data_directory, allow_download) for day in neighbour_days + span_days
    }
    missing_days = [day for day in span_days if archive_paths[day] is None]
    _report_missing_days(missing_days, start_utc, end_utc, allow_download, allow_missing_days)

    # 3. Every fit of every archive, in time order, grouped by satellite.
    fits_by_satellite = defaultdict(list)
    for day in sorted(archive_paths):
        if archive_paths[day] is not None:
            for fit in read_ucar_spire_orbit_file(archive_paths[day], kernel, satellite_id):
                fits_by_satellite[fit.satellite_id].append(fit)

    # 4. Each satellite merged, cut to the span, and each archive recorded once (its fits all name it).
    states_by_satellite = {}
    for satellite in sorted(fits_by_satellite):
        states = _states_between(merge_satellite_states(fits_by_satellite[satellite]), start_utc, end_utc)
        if states is not None:
            unique_records = tuple(dict.fromkeys(states.input_records))
            states_by_satellite[satellite] = replace(states, input_records=unique_records)
    if satellite_id is not None and satellite_id not in states_by_satellite:
        raise ValueError(f"UCAR has no orbit for satellite {satellite_id!r} from {start_utc} to {end_utc}.")
    if not states_by_satellite:
        raise ValueError(f"UCAR has no orbit for any satellite from {start_utc} to {end_utc}.")
    return states_by_satellite


def read_ucar_spire_orbit_file(
    archive_path: Path, kernel, satellite_id: str | None = None
) -> list[SatelliteStates]:
    """Every hourly orbit fit in one daily archive, as one ``SatelliteStates`` each, read in memory.

    The archive must be named as UCAR names them (``leoOrb_nrt_<YYYY>_<DDD>.tar.gz``), which gives its day.
    Each member must be a file named as UCAR names them, for that same day; its SP3 text is parsed by
    ``read_sp3_lines`` and labelled with the satellite number from its name. The archive is the input
    record of every fit. The gzip stream is read to its end, so its CRC-32 and length are checked.

    Parameters
    ----------
    archive_path
        A daily leoOrb archive (``leoOrb_nrt_<YYYY>_<DDD>.tar.gz``).
    kernel
        The leap-second kernel, for ``Epochs``.
    satellite_id
        One satellite's three-digit number (``"169"``); None reads every satellite.

    Returns
    -------
    list
        The fits, in the archive's order; empty if the satellite is not in this archive.

    Raises
    ------
    ValueError
        For an archive not named as UCAR names them, a member that is not a file, not named as UCAR names
        them, or named for another day than the archive's; a corrupt archive (download it again); a
        satellite id that is not three digits; or SP3 text ``read_sp3_lines`` cannot use.

    Example::

        fits = read_ucar_spire_orbit_file(archive_path, kernel, satellite_id="169")
        [len(fit) for fit in fits]   # e.g. [127, 163, 136, …]: about 2 h each, every 60 s
    """
    # 1. The archive's day, from its name; one input record for the whole archive.
    _check_satellite_id(satellite_id)
    archive_path = Path(archive_path)
    archive_match = ARCHIVE_NAME_PATTERN.match(archive_path.name)
    if archive_match is None:
        raise ValueError(
            f"{archive_path.name} is not named as UCAR names its daily orbit archives, such as "
            "leoOrb_nrt_2024_131.tar.gz; the name gives the day its members must belong to."
        )
    archive_day = (archive_match["year"], archive_match["day_of_year"])
    record = input_record_for(archive_path)

    # 2. One pass through the archive in memory; only the wanted members are parsed.
    fits = []
    try:
        with gzip.open(archive_path, "rb") as stream, tarfile.open(fileobj=stream, mode="r|") as archive:
            for member in archive:
                match = MEMBER_NAME_PATTERN.match(member.name)
                if not member.isfile() or match is None:
                    raise ValueError(
                        f"{archive_path.name}: unexpected member {member.name!r}; expected files named "
                        "like leoOrb_2024.131.169.12_0001.0001_sp3."
                    )
                if (match["year"], match["day_of_year"]) != archive_day:
                    raise ValueError(
                        f"{archive_path.name}: member {member.name!r} is named for day "
                        f"{match['year']}.{match['day_of_year']}, not the archive's {'.'.join(archive_day)}."
                    )
                if satellite_id is not None and match["satellite_id"] != satellite_id:
                    continue
                # ASCII, as SP3 requires; another byte shows as U+FFFD, so the parser rejects that line and
                # names the member, rather than the whole read failing with no name (as io/text_files.py).
                text = archive.extractfile(member).read().decode("ascii", errors="replace")
                lines = text.splitlines()
                fit = read_sp3_lines(lines, member.name, kernel, (record,))
                fits.append(replace(fit, satellite_id=match["satellite_id"]))

            # 3. Read the rest of the stream: tar stops at its end marker, gzip checks only at the very end.
            while stream.read(1024 * 1024):
                pass
    except (OSError, EOFError, zlib.error, tarfile.TarError) as error:
        raise ValueError(
            f"{archive_path} is corrupt ({error}). Delete it and download it again "
            "(download_ucar_spire_orbit_archive)."
        ) from error
    return fits


def local_path_for_ucar_spire_orbit_archive(data_directory: Path, day: date) -> Path:
    """Where one day's orbit archive lives: ``<data_directory>/leoOrb/<YYYY>/leoOrb_nrt_<YYYY>_<DDD>.tar.gz``.

    ``DDD`` is the day of the year, from 001. The file need not exist.

    Example::

        local_path_for_ucar_spire_orbit_archive(Path("E:/data/spire/ucar"), date(2024, 5, 10))
        # E:/data/spire/ucar/leoOrb/2024/leoOrb_nrt_2024_131.tar.gz
    """
    return Path(data_directory) / ORBIT_PRODUCT / f"{day:%Y}" / _archive_name(day)


def download_ucar_spire_orbit_archive(day: date, data_directory: Path) -> Path:
    """One day's orbit archive on disk, downloaded from UCAR first if it is not there; returns its path.

    An archive already on disk is returned without contacting UCAR: each day's archive is written once, so it
    is treated as complete. A new download goes through ``io/http_download.py::download_file`` (written to a
    ``.part`` file, then renamed), then is read to its end so gzip checks its CRC-32 and length.

    Parameters
    ----------
    day
        The UTC day of the archive.
    data_directory
        The UCAR data directory (``main_config.data_directories.ucar_spire``).

    Raises
    ------
    UcarArchiveMissingError
        If UCAR has no archive for the day (HTTP 404).
    ValueError
        If the downloaded archive is corrupt; it is deleted first, so calling again downloads it once more.
    requests.HTTPError, requests.ConnectionError, OSError
        For any other failed download, from ``download_file``; nothing is left under the archive's name.

    Example::

        ucar_directory = main_config.data_directories.ucar_spire
        archive_path = download_ucar_spire_orbit_archive(date(2024, 5, 10), ucar_directory)
    """
    # 1. An archive on disk is complete: UCAR writes each day's archive once, the day after.
    archive_path = local_path_for_ucar_spire_orbit_archive(data_directory, day)
    if archive_path.is_file():
        return archive_path

    # 2. Download it with the shared downloader; a day UCAR does not have answers 404.
    url = f"{UCAR_SPIRE_ORBIT_URL}/{day:%Y}/{day:%j}/{_archive_name(day)}"
    try:
        download_file(url, archive_path)
    except requests.HTTPError as error:
        if error.response is not None and error.response.status_code == 404:
            raise UcarArchiveMissingError(f"UCAR has no Spire orbit archive for {day} ({url}).") from error
        raise

    # 3. Check it end to end; a corrupt archive is deleted, so the next call downloads it again.
    try:
        _check_gzip_integrity(archive_path)
    except (OSError, EOFError, zlib.error) as error:
        archive_path.unlink()
        raise ValueError(
            f"The UCAR orbit archive for {day} from {url} is corrupt ({error}); it was deleted. "
            "Call again to download it once more."
        ) from error
    return archive_path


def _archive_name(day: date) -> str:
    """UCAR's name for one day's orbit archive, e.g. ``leoOrb_nrt_2024_131.tar.gz``."""
    return f"{ORBIT_PRODUCT}_nrt_{day:%Y}_{day:%j}.tar.gz"


def _check_gzip_integrity(archive_path: Path) -> None:
    """Read a gzip file to its end, so gzip compares the CRC-32 and length in its trailer with the data.

    Raises ``gzip.BadGzipFile`` (an ``OSError``) or ``zlib.error`` for corrupt data, ``EOFError`` if the file
    was cut short.
    """
    with gzip.open(archive_path, "rb") as stream:
        while stream.read(1024 * 1024):
            pass


def _check_satellite_id(satellite_id: str | None) -> None:
    """Raise ValueError unless the satellite id is None or a three-digit number, as UCAR's names write it."""
    if satellite_id is not None and not SATELLITE_ID_PATTERN.match(str(satellite_id)):
        raise ValueError(
            f"satellite_id must be a satellite's three-digit number, such as '169', got {satellite_id!r}."
        )


def _days_between(first_day: date, last_day: date) -> list[date]:
    """Every day from first_day to last_day, both included."""
    return [first_day + timedelta(days=offset) for offset in range((last_day - first_day).days + 1)]


def _archive_for_day(day: date, data_directory: Path, allow_download: bool) -> Path | None:
    """The day's archive on disk, downloaded first if missing and allowed; None if it is not available."""
    archive_path = local_path_for_ucar_spire_orbit_archive(data_directory, day)
    if archive_path.is_file():
        return archive_path
    if not allow_download:
        return None
    try:
        return download_ucar_spire_orbit_archive(day, data_directory)
    except UcarArchiveMissingError:
        return None


def _report_missing_days(
    missing_days: list[date],
    start_utc: datetime,
    end_utc: datetime,
    allow_download: bool,
    allow_missing_days: bool,
) -> None:
    """Raise FileNotFoundError naming the span's days without an archive, or warn if allowed."""
    if not missing_days:
        return
    days = ", ".join(str(day) for day in missing_days)
    where = "UCAR has none" if allow_download else "not in the data directory"
    if not allow_missing_days:
        if allow_download:
            how = "Call with allow_missing_days=True to load the other days."
        else:
            how = (
                "Call with allow_download=True to fetch them, "
                "or allow_missing_days=True to load the other days."
            )
        raise FileNotFoundError(
            f"No UCAR orbit archive for {days} (from {start_utc} to {end_utc}): {where}. {how}"
        )
    warn_every_time(
        f"No UCAR orbit archive for {days}: {where}. Loaded the other days from {start_utc} to {end_utc}.",
        UcarDaysMissingWarning,
        caller_depth=2,
    )


def _states_between(
    states: SatelliteStates, start_utc: datetime, end_utc: datetime
) -> SatelliteStates | None:
    """The states with UTC epochs in [start_utc, end_utc), as new ``SatelliteStates``; None if none are."""
    start = np.datetime64(start_utc.replace(tzinfo=None), "ns")
    end = np.datetime64(end_utc.replace(tzinfo=None), "ns")
    keep = (states.epochs.utc >= start) & (states.epochs.utc < end)
    if not np.any(keep):
        return None
    epochs = Epochs(
        utc=states.epochs.utc[keep],
        gps=states.epochs.gps[keep],
        et_s=states.epochs.et_s[keep],
        leap_second_kernel=states.epochs.leap_second_kernel,
    )
    return replace(
        states,
        epochs=epochs,
        positions_m=states.positions_m[keep],
        velocities_m_per_s=states.velocities_m_per_s[keep],
    )
