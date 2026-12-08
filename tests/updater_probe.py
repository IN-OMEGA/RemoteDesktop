"""Exercise signed upgrades, offline fallback, and failed downloads."""
import base64
import hashlib
from io import BytesIO
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from host import updater


def package(path=None):
    stream = BytesIO()
    with ZipFile(stream, 'w') as archive:
        archive.writestr('NexusView.exe', b'executable fixture')
        archive.writestr('_internal/web/index.html', b'page fixture')
        if path:
            archive.writestr(path, b'unsafe')
    return stream.getvalue()


def manifest(key, version, payload):
    metadata = json.dumps({'format': 1, 'version': version, 'size': len(payload),
                           'sha256': hashlib.sha256(payload).hexdigest()}).encode()
    return json.dumps({'payload': base64.b64encode(metadata).decode(),
                       'signature': base64.b64encode(key.sign(metadata)).decode()}).encode()


def result(root, key, version, archive, download):
    signed = manifest(key, version, archive)
    with patch.object(updater, 'urlopen', side_effect=lambda url, **_: BytesIO(
        signed if url == updater.FEED else download
    )):
        return updater.find_update(root)


def main():
    trusted, untrusted = Ed25519PrivateKey.generate(), Ed25519PrivateKey.generate()
    with TemporaryDirectory() as temp, patch.object(
        updater, 'PUBLIC_KEY', trusted.public_key().public_bytes_raw().hex()
    ), patch.object(updater,'VERSION',(0,6,0)):
        root = Path(temp)
        valid = package()
        assert result(root, trusted, '0.5.9', valid, valid) is None
        assert result(root, untrusted, '1.0.0', valid, valid) is None
        installed = result(root, trusted, '0.6.1', valid, valid)
        assert installed.read_bytes() == b'executable fixture'
        assert installed.parent.name == '0.6.1'
        with patch.object(updater, 'urlopen', side_effect=OSError('offline')):
            assert updater.find_update(root) == installed
        assert result(root, trusted, '0.6.2', valid, valid[:-1]) == installed
        assert result(root, trusted, '0.6.2', valid, bytes(len(valid))) == installed
        assert result(root, trusted, '0.6.0', valid, valid) == installed
        malformed = package('../escape.txt')
        assert result(root, trusted, '0.6.2', malformed, malformed) == installed
        assert not (root / 'versions' / '0.6.2').exists()
        assert not tuple((root / 'versions').glob('.download-*'))
        newer = result(root, trusted, '0.6.2', valid, valid)
        assert newer.parent.name == '0.6.2'
        assert installed.exists()
        with patch.object(updater.subprocess, 'Popen') as process:
            updater.launch_update(newer)
            environment = process.call_args.kwargs['env']
            assert environment['PYINSTALLER_RESET_ENVIRONMENT'] == '1'
            assert environment[updater.HANDOFF] == str(newer.resolve())
    print('PASS: signed upgrade, offline recovery, no downgrade, and safe failed extraction.')


if __name__ == '__main__':
    main()
