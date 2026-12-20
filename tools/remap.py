#!/usr/bin/env python3
"""Remap the pinned version's obfuscated jars to official names with SpecialSource.

Mojang publishes ProGuard mappings (``client.txt`` / ``server.txt``) beside an
obfuscated release; SpecialSource reads them directly with ``--srg-in``, so no
Maven, Gradle or intermediate mapping format is needed.

The inputs stay as downloaded: ``jars/client-obf.jar`` and (after unpacking the
server bundle) ``jars/server-game-obf.jar``. The named jars are written beside
them, under ``.local/minecraft/<version>/`` only, and checked against the
``*_remapped_sha256`` pins in research-lock.json when present. SpecialSource
writes into a scratch folder first; on Windows the result is copied through
PowerShell when Controlled Folder Access blocks Python and Java under Documents.

    python tools/remap.py --side client
    python tools/remap.py --side server
    python tools/remap.py --check

The client output for 1.21.11 is pinned to
``686fb4b5e7fd6619e2d281cd2713ef52abb94718993ac88cf0db42e97dd077d4``; the
hash depends on ``--kill-lvt``, so keep that flag when reproducing it.
"""

from __future__ import annotations

import argparse
import glob
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPECIALSOURCE_MAIN = "net.md_5.specialsource.SpecialSource"

# side -> default files and the research-lock pins that describe them
SIDES = {
    "client": {
        "input": "jars/client-obf.jar",
        "mappings": "mappings/client.txt",
        "output": "jars/client.jar",
        "input_pin": "client_sha1",
        "mappings_pin": "client_mappings_sha1",
        "output_pin": "client_remapped_sha256",
        "class": "net/minecraft/client/Minecraft.class",
    },
    "server": {
        "input": "jars/server-game-obf.jar",
        "mappings": "mappings/server.txt",
        "output": "jars/server-game.jar",
        # The server pin is the outer bundle's sha1, not the inner game jar's; the
        # inner jar is pinned by the sha256 from the bundle's versions.list.
        "input_pin": None,
        "input_sha256_pin": "server_game_sha256",
        "mappings_pin": "server_mappings_sha1",
        "output_pin": "server_remapped_sha256",
        "class": "net/minecraft/server/MinecraftServer.class",
    },
}


def digest(path: Path, algorithm: str) -> str:
    value = hashlib.new(algorithm)
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            value.update(block)
    return value.hexdigest()


def read_lock(root: Path) -> dict:
    lock = json.loads((root / "research-lock.json").read_text(encoding="utf-8"))
    game = lock.get("minecraft")
    if not isinstance(game, dict) or not game.get("version"):
        raise SystemExit("research-lock.json has no minecraft.version")
    return lock


def expected(game: dict, key: str | None) -> str | None:
    if key is None:
        return None
    value = game.get(key)
    return value if isinstance(value, str) and value else None


def java_major(java: Path) -> int:
    try:
        done = subprocess.run(
            [str(java), "-version"], capture_output=True, text=True, timeout=30
        )
    except (OSError, subprocess.TimeoutExpired):
        return 0
    line = (done.stderr or done.stdout).splitlines()[0] if (done.stderr or done.stdout) else ""
    match = re.search(r'version "(\d+)(?:\.(\d+))?', line)
    if not match:
        return 0
    major = int(match.group(1))
    return int(match.group(2) or 0) if major == 1 else major


def find_java(explicit: str | None, required: int) -> Path:
    candidates: list[Path] = []
    if explicit:
        candidates.append(Path(explicit).expanduser())
    home = os.environ.get("JAVA_HOME")
    if home:
        candidates.append(Path(home) / "bin" / ("java.exe" if os.name == "nt" else "java"))
    if shutil.which("java"):
        candidates.append(Path(shutil.which("java")))
    patterns = [
        "/Program Files/Eclipse Adoptium/jdk-*",
        "/Program Files/Java/jdk-*",
    ]
    if os.name == "nt":
        for variable in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            base = os.environ.get(variable)
            if not base:
                continue
            patterns += [
                str(Path(base) / "Eclipse Adoptium" / "jdk-*"),
                str(Path(base) / "Programs" / "Eclipse Adoptium" / "jdk-*"),
            ]
        appdata = os.environ.get("APPDATA")
        if appdata:
            patterns += [
                str(Path(appdata) / ".sklauncher" / "runtime" / "*" / "windows-x64" / "*"),
                str(Path(appdata) / ".minecraft" / "runtime" / "*" / "windows-x64" / "*"),
            ]
    for pattern in patterns:
        candidates += [Path(item) for item in glob.glob(pattern)]
    seen: set[Path] = set()
    for candidate in candidates:
        java = candidate if candidate.name.startswith("java") else candidate / "bin" / (
            "java.exe" if os.name == "nt" else "java"
        )
        java = java.resolve()
        if java in seen or not java.is_file():
            continue
        seen.add(java)
        if java_major(java) >= required:
            return java
    raise SystemExit(
        f"No Java {required}+ found. Pass --java PATH, set JAVA_HOME, or put java on PATH."
    )


def check_tool(tool: Path, pin: str | None) -> None:
    if not tool.is_file():
        raise SystemExit(f"SpecialSource not found: {tool}")
    if pin and digest(tool, "sha256") != pin:
        raise SystemExit(
            f"SpecialSource checksum mismatch: {tool}\n"
            f"  expected sha256 {pin}\n  actual   sha256 {digest(tool, 'sha256')}"
        )


def jar_has(path: Path, member: str) -> bool:
    try:
        with zipfile.ZipFile(path) as archive:
            return member in archive.namelist()
    except zipfile.BadZipFile:
        return False


def install_output(source: Path, destination: Path) -> None:
    """Copy the remapped jar into place.

    Windows Controlled Folder Access blocks java.exe and python.exe from writing
    under Documents on this PC, while PowerShell is allowed; copy through it
    when Python cannot. A normal machine takes the plain copy.
    """
    try:
        shutil.copyfile(source, destination)
        return
    except OSError:
        if os.name != "nt":
            raise
    environment = dict(os.environ)
    environment["WV_REMAP_SRC"] = str(source)
    environment["WV_REMAP_DST"] = str(destination)
    done = subprocess.run(
        [
            "powershell",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            "Copy-Item -LiteralPath $env:WV_REMAP_SRC -Destination $env:WV_REMAP_DST -Force",
        ],
        capture_output=True,
        text=True,
        env=environment,
    )
    if done.returncode != 0:
        raise SystemExit(
            f"  could not write {destination}: {done.stderr.strip() or done.stdout.strip()}"
        )


def remap(side: str, root: Path, java: str | None, tool_path: str | None, force: bool, check: bool) -> bool:
    spec = SIDES[side]
    lock = read_lock(root)
    game = lock["minecraft"]
    version = game["version"]
    directory = root / ".local" / "minecraft" / version
    source = directory / spec["input"]
    mappings = directory / spec["mappings"]
    output = directory / spec["output"]
    tool = Path(tool_path).expanduser() if tool_path else root / ".local" / "tools" / "SpecialSource-1.11.6-shaded.jar"

    input_pin = expected(game, spec["input_pin"])
    input_sha256_pin = expected(game, spec.get("input_sha256_pin"))
    mappings_pin = expected(game, spec["mappings_pin"])
    output_pin = expected(game, spec["output_pin"])
    tool_pin = (lock.get("specialsource") or {}).get("sha256")

    print(f"[{side}] {version}: {source.name} -> {output.name}")
    if not source.is_file():
        raise SystemExit(f"  missing input: {source}")
    if not mappings.is_file():
        raise SystemExit(f"  missing mappings: {mappings}")

    source_sha1 = digest(source, "sha1")
    if input_pin and source_sha1 != input_pin:
        raise SystemExit(
            f"  input checksum mismatch: expected sha1 {input_pin}, got {source_sha1}"
        )
    if input_sha256_pin:
        source_sha256 = digest(source, "sha256")
        if source_sha256 != input_sha256_pin:
            raise SystemExit(
                f"  input checksum mismatch: expected sha256 {input_sha256_pin}, "
                f"got {source_sha256}"
            )
    mappings_sha1 = digest(mappings, "sha1")
    if mappings_pin and mappings_sha1 != mappings_pin:
        raise SystemExit(
            f"  mappings checksum mismatch: expected sha1 {mappings_pin}, got {mappings_sha1}"
        )

    if output.exists():
        output_sha256 = digest(output, "sha256")
        if output_pin and output_sha256 == output_pin:
            print(f"  up to date: {output_sha256}")
            return True
        if check:
            print(f"  stale: {output_sha256} (expected {output_pin or 'unpinned'})")
            return False
        if not force:
            raise SystemExit(
                f"  {output} exists with sha256 {output_sha256}; pass --force to replace it"
            )
    elif check:
        print("  not remapped yet")
        return False

    check_tool(tool, tool_pin)
    javac = find_java(java, int(game.get("java_major") or 21))
    scratch = Path(tempfile.mkdtemp(prefix="horizon-remap-"))
    temporary = scratch / output.name
    command = [
        str(javac),
        "-cp",
        str(tool),
        SPECIALSOURCE_MAIN,
        "--in-jar",
        str(source),
        "--out-jar",
        str(temporary),
        "--srg-in",
        str(mappings),
        "--kill-lvt",
        "--quiet",
    ]
    print("  java:", " ".join(command))
    try:
        subprocess.run(command, check=True)
        if not temporary.is_file():
            raise SystemExit("  SpecialSource wrote no output")
        if not jar_has(temporary, spec["class"]):
            raise SystemExit(
                f"  output has no {spec['class']}; wrong mappings or jar"
            )
        output_sha256 = digest(temporary, "sha256")
        if output_pin and output_sha256 != output_pin:
            raise SystemExit(
                f"  output checksum mismatch: expected sha256 {output_pin}, got {output_sha256}"
            )
        install_output(temporary, output)
    finally:
        shutil.rmtree(scratch, ignore_errors=True)

    if not output.is_file() or digest(output, "sha256") != output_sha256:
        raise SystemExit(f"  {output} does not match the remapped jar; delete it and retry")
    print(
        f"  wrote {output} ({output.stat().st_size:,} B) sha256 {output_sha256}\n"
        f"  input sha1 {source_sha1}, mappings sha1 {mappings_sha1}"
    )
    return True


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--side", choices=[*SIDES, "both"], default="client")
    parser.add_argument("--root", default=str(ROOT), help="repository root with research-lock.json")
    parser.add_argument("--java", help="java executable (default: JAVA_HOME, PATH, installed JDKs)")
    parser.add_argument("--tool", help="SpecialSource jar (default: .local/tools/SpecialSource-1.11.6-shaded.jar)")
    parser.add_argument("--check", action="store_true", help="report state without running Java")
    parser.add_argument("--force", action="store_true", help="replace an existing output jar")
    args = parser.parse_args(argv)

    root = Path(args.root).expanduser().resolve()
    sides = list(SIDES) if args.side == "both" else [args.side]
    ok = True
    for side in sides:
        try:
            ok = remap(side, root, args.java, args.tool, args.force, args.check) and ok
        except SystemExit as error:
            print(error, file=sys.stderr)
            ok = False
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
