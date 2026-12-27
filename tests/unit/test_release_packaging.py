"""The release publisher requires a complete, correctly named set of assets."""

from __future__ import annotations

import hashlib
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "packaging/release.py"


@pytest.fixture
def downloads(tmp_path: Path) -> list[Path]:
    files = []
    for platform, desktop, server in (
        ("windows-x64", "exe", "zip"),
        ("macos-arm64", "dmg", "tar.gz"),
        ("macos-x64", "dmg", "tar.gz"),
        ("linux-x64", "AppImage", "tar.gz"),
    ):
        for product, ext in (("desktop", desktop), ("server", server)):
            asset = tmp_path / f"stedra-{product}-v0.1.1-{platform}.{ext}"
            asset.write_bytes(asset.name.encode())
            files.append(asset)
    return files


def manifest(output: Path, files: list[Path]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), "manifest", "v0.1.1", str(output), *map(str, files)],
        capture_output=True,
        text=True,
        timeout=10,
    )


def test_manifest_contains_all_eight_checksums(downloads: list[Path], tmp_path: Path) -> None:
    output = tmp_path / "SHA256SUMS"
    result = manifest(output, downloads)
    assert result.returncode == 0, result.stderr
    expected = {
        f"{hashlib.sha256(asset.read_bytes()).hexdigest()}  {asset.name}" for asset in downloads
    }
    assert set(output.read_text().splitlines()) == expected


@pytest.mark.parametrize("invalid", ["missing", "duplicate", "wrong-version"])
def test_manifest_rejects_incomplete_releases(
    downloads: list[Path], tmp_path: Path, invalid: str
) -> None:
    output = tmp_path / "SHA256SUMS"
    asset = downloads.pop()
    if invalid == "duplicate":
        downloads.append(downloads[0])
    elif invalid == "wrong-version":
        downloads.append(asset.rename(asset.with_name(asset.name.replace("v0.1.1", "v0.1.0"))))
    result = manifest(output, downloads)
    assert result.returncode != 0
    assert "Incomplete or duplicate v0.1.1 assets" in result.stderr
    assert not output.exists()
