"""Sign and prepare the two assets for a Nexus View GitHub Release."""
import argparse
import base64
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
from zipfile import ZIP_DEFLATED, ZipFile

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from host.code_store import crypt
from host.updater import EXE, MAX_ARCHIVE, MAX_EXPANDED, PUBLIC_KEY, archive_name, release_tag, version_text
from host.version import VERSION

KEY = ROOT / 'runtime' / 'nexus-update-signing.bin'


def signing_key():
    return Ed25519PrivateKey.from_private_bytes(crypt(KEY.read_bytes(), unprotect=True))


def create_key():
    key = Ed25519PrivateKey.generate()
    KEY.parent.mkdir(parents=True, exist_ok=True)
    with KEY.open('xb') as file:
        file.write(crypt(key.private_bytes_raw()))
    print(key.public_key().public_bytes_raw().hex())


def prepare(package, output):
    executable = package / EXE
    if not executable.is_file() or not (package / '_internal' / '_tk_data' / 'tk.tcl').is_file():
        raise ValueError('Point to a complete NexusView one-directory build')
    result = subprocess.run(
        ['powershell.exe', '-NoProfile', '-Command',
         '$item = Get-Item -LiteralPath ([Environment]::GetEnvironmentVariable("NEXUS_RELEASE_EXE")); $item.VersionInfo.FileVersion'],
        env={**os.environ, 'NEXUS_RELEASE_EXE': str(executable)},
        capture_output=True, text=True, check=True,
    )
    if result.stdout.strip() != version_text(VERSION) + '.0':
        raise ValueError('The executable version does not match host/version.py')
    key = signing_key()
    if key.public_key().public_bytes_raw().hex() != PUBLIC_KEY:
        raise ValueError('The signing key does not match the public key embedded in Nexus View')
    output.mkdir(parents=True, exist_ok=True)
    archive = output / archive_name(VERSION)
    temporary = archive.with_suffix('.zip.tmp')
    try:
        with ZipFile(temporary, 'w', compression=ZIP_DEFLATED, compresslevel=4) as zip_file:
            expanded = 0
            for path in sorted(package.rglob('*')):
                if not path.is_file():
                    continue
                relative = path.relative_to(package)
                if len(relative.parts) > 1 and relative.parts[0] != '_internal':
                    continue
                if len(relative.parts) == 1 and relative.name not in (EXE, 'README.md'):
                    continue
                if any(part.startswith('.env') or part.endswith('.bin') for part in relative.parts):
                    continue
                expanded += path.stat().st_size
                if expanded > MAX_EXPANDED:
                    raise ValueError('Release exceeds installation limits')
                zip_file.write(path, relative.as_posix())
        size = temporary.stat().st_size
        if size > MAX_ARCHIVE:
            raise ValueError('Release exceeds download limits')
        with temporary.open('rb') as file:
            digest = hashlib.file_digest(file, 'sha256').hexdigest()
        payload = json.dumps({'format': 1, 'version': version_text(VERSION), 'size': size,
                              'sha256': digest}, sort_keys=True).encode()
        raw = json.dumps({'payload': base64.b64encode(payload).decode(),
                          'signature': base64.b64encode(key.sign(payload)).decode()})
        temporary.replace(archive)
        manifest = output / 'nexus-update.json'
        manifest.write_text(raw, encoding='ascii')
    finally:
        temporary.unlink(missing_ok=True)
    print(f'{release_tag(VERSION)}\n{archive}\n{manifest}')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--generate-key', action='store_true')
    parser.add_argument('--package', type=Path, default=ROOT / 'dist' / 'NexusView')
    parser.add_argument('--output', type=Path, default=ROOT / 'runtime' / 'nexus-update-assets')
    options = parser.parse_args()
    if options.generate_key:
        create_key()
    else:
        prepare(options.package.resolve(), options.output.resolve())
