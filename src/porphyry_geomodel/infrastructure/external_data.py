"""Scripted, checksummed download of the public regional data (USGS OFR 2008-1155, Natural Earth).

Files are cached in ``data/external``: a present file whose SHA-256 matches is never downloaded
again. A checksum mismatch fails loudly (``review and update the pin``, see
``docs/research/public-data-sources.md``). Only the standard library is used.
"""

import hashlib
import time
import urllib.request
from dataclasses import dataclass
from datetime import date
from pathlib import Path

CHUNK = 1 << 16
USER_AGENT = "porphyry-geomodel-downloader/0.1 (public-data fetch; no credentials)"


@dataclass(frozen=True)
class ExternalFile:
    """One pinned public file."""

    name: str
    url: str
    sha256: str
    license: str
    note: str = ""


OFR_LICENSE = (
    "USGS-authored, U.S. public domain per USGS policy - to confirm on the landing page "
    "(https://pubs.usgs.gov/publication/ofr20081155)"
)
NE_LICENSE = "Public domain (https://www.naturalearthdata.com/about/terms-of-use/)"

FILES = (
    ExternalFile(
        "PorCuTX2008.txt",
        "https://pubs.usgs.gov/of/2008/1155/data/PorCuTX2008.txt",
        "4c3b05ed53da331dd8ee52b3584cc25d43d674a37c9077bb2197e89a3c957a1c",
        OFR_LICENSE,
        "Porphyry copper deposits of the world, tab-delimited, Mac Roman encoding",
    ),
    ExternalFile(
        "PorCu_meta.txt",
        "https://pubs.usgs.gov/of/2008/1155/data/PorCu_meta.txt",
        "da19a86d24c420740b887670a2a4149e7e56cac4ccd74ee4d02cc731de88188c",
        OFR_LICENSE,
        "FGDC metadata of the OFR 2008-1155 files",
    ),
    ExternalFile(
        "ne_50m_admin_0_countries.zip",
        "https://naciscdn.org/naturalearth/50m/cultural/ne_50m_admin_0_countries.zip",
        "5fed433373581fa648920435f937d95f2d3c0200e067409c6478dcdf1b853139",
        NE_LICENSE,
        "Natural Earth 1:50m countries (location map inset)",
    ),
)


class ChecksumError(RuntimeError):
    """Downloaded or cached bytes do not match the pinned SHA-256."""


def sha256_of(path: Path) -> str:
    """Streaming SHA-256 of a file."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _download(url: str, target: Path, retries: int = 3, timeout: float = 60.0) -> None:
    part = target.with_suffix(target.suffix + ".part")
    last: Exception | None = None
    for attempt in range(retries):
        try:
            request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
            with (
                urllib.request.urlopen(request, timeout=timeout) as response,
                part.open("wb") as out,
            ):
                for chunk in iter(lambda: response.read(CHUNK), b""):
                    out.write(chunk)
            part.replace(target)
            return
        except OSError as exc:  # URLError and timeouts are OSError subclasses
            last = exc
            time.sleep(2.0 * (attempt + 1))
    part.unlink(missing_ok=True)
    raise ConnectionError(f"could not download {url}: {last}")


def fetch(file: ExternalFile, directory: Path) -> tuple[Path, bool]:
    """Ensure ``file`` is in ``directory``; returns ``(path, downloaded_now)``."""
    directory.mkdir(parents=True, exist_ok=True)
    target = directory / file.name
    if target.exists():
        if sha256_of(target) == file.sha256:
            return target, False
        target.unlink()
    _download(file.url, target)
    actual = sha256_of(target)
    if actual != file.sha256:
        target.unlink()
        raise ChecksumError(
            f"{file.name}: expected {file.sha256}, got {actual}; review and update the pin"
        )
    return target, True


def sources_markdown(files: tuple[ExternalFile, ...], retrieved: date, directory: Path) -> str:
    """Render ``SOURCES.md`` (URL, SHA-256, retrieval date, license) for the files present."""
    lines = [
        "# External data sources",
        "",
        "Public regional context only, never the deposit's data (the deposit is synthetic and",
        "fictional). Files are downloaded by `pgm external` with the pinned SHA-256 below; they are",
        "not committed (see `.gitignore`).",
        "",
        "| File | URL | SHA-256 | Retrieved | License |",
        "|---|---|---|---|---|",
    ]
    for f in files:
        present = (directory / f.name).exists()
        when = retrieved.isoformat() if present else "not retrieved"
        lines.append(f"| `{f.name}` | {f.url} | `{f.sha256}` | {when} | {f.license} |")
    lines += [
        "",
        "Notes:",
        "",
        "- `PorCuTX2008.txt` is read as Mac Roman; a grade of 0 means missing; names are stripped.",
        "- Credit: Singer, D.A., Berger, V.I., and Moring, B.C., 2008, Porphyry copper deposits of the",
        "  world: database and grade and tonnage models, 2008: U.S. Geological Survey Open-File",
        "  Report 2008-1155 (citation from background knowledge; confirm on the landing page).",
        "- Natural Earth needs no credit; 'Made with Natural Earth' is optional.",
        "- MRDS is not used (ADR-0006).",
    ]
    return "\n".join(lines) + "\n"


def fetch_all(directory: Path, files: tuple[ExternalFile, ...] = FILES) -> list[tuple[str, bool]]:
    """Fetch every file and write ``SOURCES.md``; returns ``(name, downloaded_now)`` pairs."""
    done = [(f.name, fetch(f, directory)[1]) for f in files]
    (directory / "SOURCES.md").write_text(
        sources_markdown(files, date.today(), directory), encoding="utf-8", newline="\n"
    )
    return done
