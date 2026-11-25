"""UCAR's near-real-time Spire orbits (leoOrb): daily archives on disk, downloaded when asked.

UCAR's COSMIC Data Analysis and Archive Center (CDAAC) publishes Spire's GNSS radio-occultation data bought by
NOAA, with one ``.tar.gz`` archive per product per day. Each leoOrb archive holds one SP3-c file per satellite
per hour: a ~2 h orbit fit by UCAR, every 60 s, in IGS08, on GPS time. Server:
``https://data.cosmic.ucar.edu/gnss-ro/spire/noaa/nrt/level1b/<YYYY>/<DDD>/``.

Archives are kept exactly as downloaded, at ``<data directory>/leoOrb/<YYYY>/leoOrb_nrt_<YYYY>_<DDD>.tar.gz``
(UCAR's file names, one folder per year), and read in memory, never unpacked. UCAR writes each day's archive
once, the day after, so an archive on disk is treated as complete: it is never fetched again. UCAR publishes
no checksums; each download is checked with gzip's own CRC-32 and length.

Read first: ``download_ucar_spire_orbit_archive``, then ``local_path_for_ucar_spire_orbit_archive``.
"""

import gzip
import zlib
from datetime import date
from pathlib import Path

import requests

from leodragkit.io.http_download import download_file

UCAR_SPIRE_ORBIT_URL = "https://data.cosmic.ucar.edu/gnss-ro/spire/noaa/nrt/level1b"
ORBIT_PRODUCT = "leoOrb"


class UcarArchiveMissingError(FileNotFoundError):
    """UCAR has no orbit archive for a day (HTTP 404): its record has gaps, e.g. 2021-01-16 to 2021-09-07."""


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
