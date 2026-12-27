"""The release publisher requires a complete, correctly named set of assets."""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from stedra import __version__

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


@pytest.mark.parametrize(
    ("target", "desktop_ext", "server_ext", "executable"),
    [
        ("windows-x64", "exe", "zip", "sted.exe"),
        ("linux-x64", "AppImage", "tar.gz", "sted"),
    ],
)
def test_stage_includes_installation_guide_in_server_archive(
    tmp_path: Path, target: str, desktop_ext: str, server_ext: str, executable: str
) -> None:
    desktop = tmp_path / "desktop"
    desktop.mkdir()
    (desktop / f"Stedra.{desktop_ext}").write_bytes(b"desktop installer")
    server = tmp_path / "sted"
    (server / "_internal").mkdir(parents=True)
    (server / executable).write_bytes(b"server executable")
    output = tmp_path / "downloads"
    tag = f"v{__version__}"

    result = subprocess.run(
        [sys.executable, str(SCRIPT), "stage", target, tag, *map(str, (desktop, server, output))],
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode == 0, result.stderr

    extracted = tmp_path / "extracted"
    archive = output / f"stedra-server-{tag}-{target}.{server_ext}"
    shutil.unpack_archive(archive, extracted, filter="data" if server_ext == "tar.gz" else None)
    guide = SCRIPT.parent / "server/README.md"
    assert (extracted / "sted/README.md").read_bytes() == guide.read_bytes()
    assert (extracted / "sted" / executable).is_file()
    assert (extracted / "sted/_internal").is_dir()


def test_verify_rejects_server_archive_without_readme(tmp_path: Path) -> None:
    server = tmp_path / "sted"
    server.mkdir()
    (server / "sted.exe").write_bytes(b"server executable")
    tag = f"v{__version__}"
    shutil.make_archive(str(tmp_path / f"stedra-server-{tag}-windows-x64"), "zip", tmp_path, "sted")

    result = subprocess.run(
        [sys.executable, str(SCRIPT), "verify", "windows-x64", tag, str(tmp_path)],
        capture_output=True,
        text=True,
        timeout=10,
    )
    assert result.returncode != 0
    assert "must include the current Server README at sted/README.md" in result.stderr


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
