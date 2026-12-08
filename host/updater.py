"""Install signed Nexus View releases side by side before starting the host."""
import base64
import hashlib
import json
import logging
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.request import urlopen
from zipfile import ZipFile

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

from host.version import VERSION


RELEASES = 'https://github.com/IN-OMEGA/RemoteDesktop/releases'
FEED = RELEASES + '/latest/download/nexus-update.json'
PUBLIC_KEY = '386e9673acfa7e0d784bcca616b4fbe9258568a014171f93b07c9279da8a3e7c'
MAX_ARCHIVE = 500 * 1024 * 1024
MAX_EXPANDED = 1024 * 1024 * 1024
MAX_MANIFEST = 16 * 1024
EXE = 'NexusView.exe'
HANDOFF = 'NEXUS_UPDATE_HANDOFF'


def version_text(version):
    return '.'.join(map(str, version))


def release_tag(version):
    return 'nexus-v' + version_text(version)


def archive_name(version):
    return f'NexusView-{version_text(version)}-windows-x64.zip'


def verify_manifest(raw):
    if len(raw) > MAX_MANIFEST:
        raise ValueError('Manifest too large')
    envelope = json.loads(raw)
    payload = base64.b64decode(envelope['payload'], validate=True)
    signature = base64.b64decode(envelope['signature'], validate=True)
    Ed25519PublicKey.from_public_bytes(bytes.fromhex(PUBLIC_KEY)).verify(signature, payload)
    manifest = json.loads(payload)
    version = manifest['version']
    if manifest['format'] != 1 or not re.fullmatch(r'(0|[1-9]\d{0,5})(\.(0|[1-9]\d{0,5})){2}', version):
        raise ValueError('Unsupported manifest or version')
    if not re.fullmatch('[a-f0-9]{64}', manifest['sha256']):
        raise ValueError('Invalid release digest')
    if type(manifest['size']) is not int or not 0 < manifest['size'] <= MAX_ARCHIVE:
        raise ValueError('Invalid release size')
    return tuple(map(int, version.split('.'))), manifest


def installed_update(root):
    candidates = []
    for receipt in root.glob('*/nexus-update.json'):
        try:
            version, _ = verify_manifest(receipt.read_bytes())
            executable = receipt.parent / EXE
            if receipt.parent.name == version_text(version) and version > VERSION and executable.is_file():
                candidates.append((version, executable))
        except Exception:
            logging.warning('Ignored an invalid Nexus View update receipt')
    return max(candidates, default=(VERSION, None))


def extract_package(archive, destination):
    with ZipFile(archive) as package:
        members = package.infolist()
        if len(members) > 20000 or sum(item.file_size for item in members) > MAX_EXPANDED:
            raise ValueError('Update exceeds extraction limits')
        seen = set()
        for item in members:
            path = PurePosixPath(item.filename)
            if (path.is_absolute() or not path.parts or '..' in path.parts
                    or any(':' in part or '\\' in part or part.endswith(('.', ' ')) for part in path.parts)):
                raise ValueError('Unsafe path in release')
            key = str(path).casefold()
            if key in seen:
                raise ValueError('Duplicate path in release')
            seen.add(key)
            target = destination.joinpath(*path.parts)
            if item.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with package.open(item) as source, target.open('xb') as output:
                    shutil.copyfileobj(source, output)
    if not (destination / EXE).is_file() or not (destination / '_internal' / 'web' / 'index.html').is_file():
        raise ValueError('Release is missing application files')


def install_update(root, raw, version, manifest):
    url = f'{RELEASES}/download/{release_tag(version)}/{archive_name(version)}'
    with tempfile.TemporaryDirectory(prefix='.download-', dir=root) as temporary:
        work = Path(temporary)
        archive = work / 'release.zip'
        digest = hashlib.sha256()
        size = 0
        deadline = time.monotonic() + 300
        with urlopen(url, timeout=12) as response, archive.open('wb') as output:
            while chunk := response.read(256 * 1024):
                if time.monotonic() > deadline:
                    raise TimeoutError('Update download timed out')
                size += len(chunk)
                if size > manifest['size']:
                    raise ValueError('Release exceeds signed size')
                digest.update(chunk)
                output.write(chunk)
        if size != manifest['size'] or digest.hexdigest() != manifest['sha256']:
            raise ValueError('Release checksum mismatch')
        extracted = work / 'app'
        extracted.mkdir()
        extract_package(archive, extracted)
        (extracted / 'nexus-update.json').write_bytes(raw)
        destination = root / version_text(version)
        if destination.exists():
            destination.rename(work / 'incomplete')
        extracted.rename(destination)
    return destination / EXE


def find_update(log_dir):
    root = log_dir / 'versions'
    root.mkdir(parents=True, exist_ok=True)
    cached, executable = installed_update(root)
    try:
        with urlopen(FEED, timeout=4) as response:
            raw = response.read(MAX_MANIFEST + 1)
        latest, manifest = verify_manifest(raw)
        if latest > cached:
            logging.info('Downloading Nexus View %s', version_text(latest))
            return install_update(root, raw, latest, manifest)
    except Exception as exc:
        logging.warning('Update check or installation failed: %s', exc)
    return executable


def launch_update(executable):
    env = os.environ.copy()
    env['PYINSTALLER_RESET_ENVIRONMENT'] = '1'
    env[HANDOFF] = str(executable.resolve())
    legacy_env = Path(sys.executable).parent / '.env'
    if 'NEXUS_ENV_FILE' not in env and legacy_env.is_file():
        env['NEXUS_ENV_FILE'] = str(legacy_env)
    subprocess.Popen([str(executable), *sys.argv[1:]], env=env)


def handed_off():
    target = os.environ.pop(HANDOFF, '')
    return bool(target and Path(target).resolve() == Path(sys.executable).resolve())
