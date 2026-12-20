#!/usr/bin/env python3
"""Package a built horizon-client with its prepared resources.

The default 26.3 edition is a private tarball for one of your own Linux or macOS
machines. The 1.21.11 edition is the launcher package the installer downloads:
horizon-windows-x64-1.21.11.zip, one top-level horizon-windows-x64 folder holding
horizon-client.exe, horizon-prepare.exe, horizon-wasm-std.wasm and resources/.
Both are recorded in SHA256SUMS beside the archive. The resources are Mojang
assets: keep the output in ignored .local/ and never publish or commit it.

    cargo build --release -p horizon-game -p horizon-client-lib --bins
    python3 tools/package_native_client.py

    cargo build --profile fast -p horizon-game -p horizon-prepare
    python3 tools/package_native_client.py --edition 1.21.11
"""
import argparse
import hashlib
import io
import json
import platform
import subprocess
import tarfile
import zipfile
from pathlib import Path

try:
    from . import lab
except ImportError:
    import lab

ROOT = Path(__file__).resolve().parent.parent
LOCAL = ROOT / '.local'
# Inputs of the exporters, not read by the game at runtime.
SKIP = {'classes', 'client-classes', 'export.log', 'model-state-export.log'}

# What separates the editions: the folder the archive unpacks to, its format and
# name, and the resources horizon-prepare made for that Minecraft version.
EDITIONS = {
    '26.3': {
        'folder': 'horizon',
        'format': 'tar.gz',
        'name': None,  # horizon-<version>-<commit>-<platform>
        'resources': lab.RESOURCES,
    },
    '1.21.11': {
        'folder': 'horizon-windows-x64',
        'format': 'zip',
        'name': 'horizon-windows-x64-1.21.11',
        'resources': LOCAL / 'horizon-client' / '1.21.11',
    },
}

LAUNCHER = r'''#!/bin/sh
# Starts Horizon. Saves and options.txt live in $HORIZON_HOME
# (default ~/.local/share/horizon), so unpacking an update keeps them.
here=$(cd "$(dirname "$0")" && pwd)
if [ "$1" = "--install" ]; then
    apps="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
    mkdir -p "$apps"
    cat > "$apps/horizon.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Horizon
Comment=Minecraft Java Edition @MINECRAFT@ in Rust
Exec="$here/horizon.sh"
Icon=$here/horizon.png
Terminal=false
Categories=Game;
EOF
    echo "Added Horizon to the application menu ($apps/horizon.desktop)"
    exit 0
fi
home="${HORIZON_HOME:-${XDG_DATA_HOME:-$HOME/.local/share}/horizon}"
mkdir -p "$home"
cd "$home" || exit 1
exec "$here/horizon-client" "$@"
'''

README = '''Horizon {version} ({commit}) for {platform}

Run ./horizon.sh (add --help for options, e.g. --render-distance 24 or --creative).
./horizon.sh --install adds Horizon to the application menu.

Saves and options.txt are kept in ~/.local/share/horizon (override with HORIZON_HOME).
Esc pauses and releases the mouse; F3 shows the debug screen.

The resources folder contains Mojang's game assets for personal use only;
do not redistribute this archive.
'''


def git(*args):
    return subprocess.run(['git', *args], cwd=ROOT, check=True, capture_output=True, text=True).stdout.strip()


def commit_id():
    return git('rev-parse', '--short', 'HEAD') + ('-dirty' if git('status', '--porcelain', '--untracked-files=no') else '')


def add_bytes(tar, name, data, mode=0o644):
    info = tarfile.TarInfo(name)
    info.size = len(data)
    info.mode = mode
    tar.addfile(info, io.BytesIO(data))


def program(folder, stem):
    """A built program beside the binary: Cargo's bare name, or its .exe on Windows."""
    for name in (stem, f'{stem}.exe'):
        path = Path(folder) / name
        if path.is_file():
            return path
    return None


def update_sums(path, digest, name):
    """Add this archive's line to SHA256SUMS, or replace it; every other line keeps its bytes."""
    lines = []
    if path.is_file():
        with path.open(encoding='utf-8', newline='') as stream:
            lines = stream.readlines()
    lines = [line for line in lines if line.split()[-1:] != [name]]
    ending = '\r\n' if lines and lines[-1].endswith('\r\n') else '\n'
    if lines and not lines[-1].endswith(('\n', '\r')):
        lines[-1] += ending
    lines.append(f'{digest}  {name}{ending}')
    with path.open('w', encoding='utf-8', newline='') as stream:
        stream.writelines(lines)


def package_tar(args):
    """The 26.3 private tarball: horizon/horizon-client, horizon.sh, the resources, a README."""
    system = {'Linux': 'linux', 'Darwin': 'macos'}.get(platform.system())
    if system is None:
        raise SystemExit(f'unsupported platform {platform.system()}: Horizon targets Linux and macOS')
    machine = {'AMD64': 'x86_64', 'arm64': 'aarch64'}.get(platform.machine(), platform.machine())
    plat = f'{system}-{machine}'
    commit = commit_id()
    version = '0.1.0'
    name = f'horizon-{version}-{commit}-{plat}'

    archive = args.out / f'{name}.tar.gz'
    with tarfile.open(archive, 'w:gz', compresslevel=1) as tar:
        tar.add(args.binary, 'horizon/horizon-client')
        tar.add(ROOT / 'LICENSE', 'horizon/LICENSE')
        tar.add(ROOT / 'LICENSES', 'horizon/LICENSES')  # the GPL text the LGPL needs beside it (section 4b)
        tar.add(ROOT / 'THIRD_PARTY_NOTICES.md', 'horizon/THIRD_PARTY_NOTICES.md')
        ctl = lab.binary(args.binary.parent, 'horizon-ctl')  # built with --bins: scripts and agents play through it
        if ctl.is_file():
            tar.add(ctl, 'horizon/horizon-ctl')
        add_bytes(tar, 'horizon/horizon.sh', LAUNCHER.replace('@MINECRAFT@', lab.VERSION).encode(), 0o755)
        tar.add(ROOT / 'docs/media/icon-256.png', 'horizon/horizon.png')
        add_bytes(tar, 'horizon/README.txt', README.format(version=version, commit=commit, platform=plat).encode())
        for path in sorted(args.resources.iterdir()):
            if path.name not in SKIP:
                tar.add(path, f'horizon/resources/{path.name}')
    return archive


def package_zip(args, edition):
    """The launcher package: one top-level folder, the programs the installer starts, and the resources."""
    root = edition['folder']
    archive = args.out / f"{edition['name']}.zip"
    with zipfile.ZipFile(archive, 'w', zipfile.ZIP_DEFLATED, compresslevel=1) as package:
        package.write(args.binary, f'{root}/horizon-client.exe')
        prepare = program(args.binary.parent, 'horizon-prepare')
        if prepare is None:
            print(f'warning: horizon-prepare.exe is not beside {args.binary}; the launcher expects it in the package')
        else:
            package.write(prepare, f'{root}/horizon-prepare.exe')
        wasm = Path(args.binary.parent) / 'horizon-wasm-std.wasm'
        if not wasm.is_file():
            print(f'warning: horizon-wasm-std.wasm is not beside {args.binary}; the launcher expects it in the package')
        else:
            package.write(wasm, f'{root}/horizon-wasm-std.wasm')
        for name in ('LICENSE', 'LICENSES', 'THIRD_PARTY_NOTICES.md'):
            package.write(ROOT / name, f'{root}/{name}')
        for path in sorted(args.resources.iterdir()):
            if path.name in SKIP:
                continue
            for child in (sorted(path.rglob('*')) if path.is_dir() else [path]):
                if child.is_file():
                    package.write(child, f'{root}/resources/{child.relative_to(args.resources).as_posix()}')
    return archive


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--edition', choices=list(EDITIONS), default='26.3',
                        help='game edition to package: 26.3 (default) is the private Linux/macOS tar.gz; '
                             '1.21.11 is the Windows launcher zip horizon-windows-x64-1.21.11.zip')
    parser.add_argument('--binary', type=Path,
                        help='built horizon-client (default: cargo release target; 1.21.11: target/fast/horizon-client.exe)')
    parser.add_argument('--resources', type=Path,
                        help='prepared resources (default: .local/horizon-client/<edition>)')
    parser.add_argument('--out', type=Path, default=LOCAL / 'dist')
    args = parser.parse_args()
    edition = EDITIONS[args.edition]
    if args.resources is None:
        args.resources = edition['resources']

    if args.binary is None:
        if edition['format'] == 'zip':
            args.binary = lab.cargo_target() / 'fast' / 'horizon-client.exe'
        else:
            metadata = json.loads(subprocess.run(
                ['cargo', 'metadata', '--format-version', '1', '--no-deps'],
                cwd=ROOT, check=True, capture_output=True, text=True).stdout)
            args.binary = Path(metadata['target_directory']) / 'release/horizon-client'
    if not args.binary.is_file():
        profile = '--profile fast' if edition['format'] == 'zip' else '--release'
        raise SystemExit(f'missing {args.binary}: run cargo build {profile} -p horizon-game')
    if not (args.resources / 'horizon-resources.json').is_file():
        raise SystemExit(f'missing prepared resources in {args.resources}: run horizon-prepare --prepare (cargo run --release -p horizon-prepare -- --prepare)')
    if not (args.resources / 'assets/minecraft/sounds.json').is_file():
        print('warning: no sound assets; run cargo run -p horizon-prepare -- sounds for audio')

    args.out.mkdir(parents=True, exist_ok=True)
    archive = package_zip(args, edition) if edition['format'] == 'zip' else package_tar(args)
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    update_sums(args.out / 'SHA256SUMS', digest, archive.name)
    if edition['format'] == 'tar.gz':
        (args.out / f'{archive.name}.sha256').write_text(f'{digest}  {archive.name}\n')
    print(f'{archive} ({archive.stat().st_size / 1e6:.0f} MB)\nsha256 {digest}')


if __name__ == '__main__':
    main()
