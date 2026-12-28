"""Stage, smoke-test, and validate the native release assets."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import runpy
import shutil
import subprocess
import tempfile
import zipfile
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

from server.smoke import smoke

ROOT = Path(__file__).resolve().parents[1]
SERVER_README = ROOT / "packaging/server/README.md"
BUNDLE_README = ROOT / "packaging/bundle/README.md"
TARGETS = {
    "windows-x64": ("exe", "zip"),
    "macos-arm64": ("dmg", "tar.gz"),
    "macos-x64": ("dmg", "tar.gz"),
    "linux-x64": ("AppImage", "tar.gz"),
}


def names(tag: str, target: str) -> tuple[str, str]:
    desktop, server = TARGETS[target]
    return f"stedra-desktop-{tag}-{target}.{desktop}", f"stedra-server-{tag}-{target}.{server}"


def bundle_name(tag: str, target: str) -> str:
    return f"stedra-bundle-{tag}-{target}.zip"


def require_release_file(asset: Path) -> None:
    if not asset.is_file() or asset.stat().st_size == 0:
        raise ValueError(f"Missing or empty release file: {asset}")


def bundle(target: str, tag: str, directory: Path) -> None:
    assets = [directory / name for name in names(tag, target)]
    for asset in (*assets, BUNDLE_README):
        require_release_file(asset)
    with zipfile.ZipFile(directory / bundle_name(tag, target), "w", zipfile.ZIP_STORED) as archive:
        for asset in assets:
            archive.write(asset, asset.name)
        archive.write(BUNDLE_README, "README.md")


def verify_bundle(target: str, tag: str, directory: Path) -> None:
    assets = names(tag, target)
    path = directory / bundle_name(tag, target)
    with zipfile.ZipFile(path) as archive:
        if sorted(archive.namelist()) != sorted((*assets, "README.md")):
            raise ValueError(f"{path.name} must contain {', '.join(assets)} and README.md")
        for name in assets:
            with archive.open(name) as bundled, (directory / name).open("rb") as standalone:
                if (
                    hashlib.file_digest(bundled, "sha256").digest()
                    != hashlib.file_digest(standalone, "sha256").digest()
                ):
                    raise ValueError(f"{path.name}: {name} does not match standalone {name}")
        if archive.read("README.md") != BUNDLE_README.read_bytes():
            raise ValueError(f"{path.name} must include the current bundle README")


def stage(target: str, tag: str, desktop: Path, server: Path, output: Path) -> None:
    server_version = runpy.run_path(str(ROOT / "src/stedra/__init__.py"))["__version__"]
    desktop_version = json.loads((ROOT / "app/package.json").read_text(encoding="utf-8"))["version"]
    if f"v{server_version}" != tag or f"v{desktop_version}" != tag:
        raise ValueError(f"{tag} does not match Desktop {desktop_version}, Server {server_version}")
    desktop_name, server_name = names(tag, target)
    desktop_ext, server_ext = TARGETS[target]
    installers = list(desktop.glob(f"*.{desktop_ext}"))
    if len(installers) != 1:
        raise ValueError(f"Expected one {desktop_ext} installer in {desktop}, got {installers}")
    executable = server / ("sted.exe" if target.startswith("windows-") else "sted")
    if not executable.is_file() or not (server / "_internal").is_dir():
        raise ValueError(f"Server output must contain {executable.name} and _internal: {server}")

    output.mkdir(parents=True, exist_ok=True)
    shutil.copy2(SERVER_README, server / "README.md")
    shutil.copy2(installers[0], output / desktop_name)
    fmt = "zip" if target.startswith("windows-") else "gztar"
    archive_base = output / server_name.removesuffix(f".{server_ext}")
    shutil.make_archive(str(archive_base), fmt, server.parent, server.name)
    bundle(target, tag, output)


def checksum_manifest(tag: str, assets: list[Path]) -> str:
    expected = {name for target in TARGETS for name in names(tag, target)}
    expected.update(bundle_name(tag, target) for target in TARGETS)
    actual = {asset.name for asset in assets}
    if len(assets) != len(actual) or actual != expected:
        raise ValueError(
            f"Incomplete or duplicate {tag} assets; missing: {sorted(expected - actual)}, "
            f"unexpected: {sorted(actual - expected)}"
        )
    lines = []
    for asset in sorted(assets, key=lambda path: path.name):
        require_release_file(asset)
        with asset.open("rb") as stream:
            digest = hashlib.file_digest(stream, "sha256").hexdigest()
        lines.append(f"{digest}  {asset.name}\n")
    return "".join(lines)


@contextmanager
def installed_desktop(installer: Path, target: str, scratch: Path) -> Iterator[Path]:
    if target.startswith("macos-"):
        mount = scratch / "image"
        subprocess.run(
            [
                "hdiutil", "attach", str(installer), "-readonly", "-nobrowse",
                "-mountpoint", str(mount),
            ],
            check=True,
            timeout=90,
        )
        try:
            yield mount / "Stedra.app/Contents/MacOS/Stedra"
        finally:
            subprocess.run(["hdiutil", "detach", str(mount)], check=True, timeout=30)
    elif target.startswith("windows-"):
        install = scratch / "app"
        # NSIS requires its final /D argument to be unquoted, even when the path contains spaces.
        subprocess.run(f'"{installer}" /S /D={install}', check=True, timeout=120)
        try:
            yield install / "Stedra.exe"
        finally:
            uninstaller = install / "Uninstall Stedra.exe"
            if uninstaller.is_file():
                # Run in place so NSIS does not spawn a detached copy during cleanup.
                subprocess.run(f'"{uninstaller}" /S _?={install}', check=True, timeout=90)
    else:
        with (scratch / "appimage.log").open("w+", encoding="utf-8") as log:
            result = subprocess.run(
                [str(installer), "--appimage-extract"],
                cwd=scratch,
                stdout=log,
                stderr=subprocess.STDOUT,
                timeout=90,
            )
            if result.returncode:
                log.seek(0)
                raise RuntimeError(f"AppImage extraction failed:\n{log.read()}")
        yield scratch / "squashfs-root/stedra-app"


def verify(target: str, tag: str, directory: Path) -> None:
    desktop, server = names(tag, target)
    with tempfile.TemporaryDirectory(prefix="stedra-install-") as scratch:
        path = Path(scratch)
        fmt = "zip" if target.startswith("windows-") else "gztar"
        archive_filter = "data" if fmt == "gztar" else None
        shutil.unpack_archive(directory / server, path, fmt, filter=archive_filter)
        readme = path / "sted/README.md"
        if not readme.is_file() or readme.read_bytes() != SERVER_README.read_bytes():
            raise ValueError(f"{server} must include the current Server README at sted/README.md")
        verify_bundle(target, tag, directory)
        executable = path / "sted" / ("sted.exe" if fmt == "zip" else "sted")
        with installed_desktop(directory / desktop, target, path) as installed:
            smoke(executable, tag.removeprefix("v"), installed)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    stage_args = commands.add_parser("stage")
    stage_args.add_argument("target", choices=TARGETS)
    stage_args.add_argument("tag")
    stage_args.add_argument("desktop", type=Path)
    stage_args.add_argument("server", type=Path)
    stage_args.add_argument("output", type=Path)
    for command in ("bundle", "verify"):
        target_args = commands.add_parser(command)
        target_args.add_argument("target", choices=TARGETS)
        target_args.add_argument("tag")
        target_args.add_argument("directory", type=Path)
    manifest_args = commands.add_parser("manifest")
    manifest_args.add_argument("tag")
    manifest_args.add_argument("output", type=Path)
    manifest_args.add_argument("assets", type=Path, nargs="+")
    args = parser.parse_args()
    if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", args.tag):
        parser.error(f"Expected a vMAJOR.MINOR.PATCH release tag, got {args.tag!r}")
    if args.command == "stage":
        stage(args.target, args.tag, args.desktop, args.server, args.output)
    elif args.command == "bundle":
        bundle(args.target, args.tag, args.directory)
        verify_bundle(args.target, args.tag, args.directory)
    elif args.command == "verify":
        verify(args.target, args.tag, args.directory.resolve())
    else:
        args.output.write_text(checksum_manifest(args.tag, args.assets), encoding="ascii")


if __name__ == "__main__":
    main()
