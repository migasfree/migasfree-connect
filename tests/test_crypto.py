import datetime
import os
import sys
import tempfile
import unittest

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(current_dir)
sys.path.insert(0, project_root)

from migasfree_connect.utils import crypto as mfc  # noqa: E402


def _create_self_signed_pem(attributes) -> bytes:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = issuer = x509.Name(attributes)
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - datetime.timedelta(minutes=5))
        .not_valid_after(now + datetime.timedelta(days=1))
        .sign(key, hashes.SHA256())
    )
    return cert.public_bytes(serialization.Encoding.PEM)


class TestExtractCN(unittest.TestCase):
    def test_extract_cn_success_with_cn(self):
        pem = _create_self_signed_pem([
            x509.NameAttribute(NameOID.COMMON_NAME, 'agent-name'),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, 'migasfree'),
        ])
        with tempfile.TemporaryDirectory() as tmpdir:
            cert_path = os.path.join(tmpdir, 'cert.pem')
            with open(cert_path, 'wb') as f:
                f.write(pem)
            self.assertEqual(mfc.extract_cn_from_cert(cert_path), 'agent-name')

    def test_extract_cn_fallback_without_cn(self):
        pem = _create_self_signed_pem([
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, 'migasfree'),
        ])
        with tempfile.TemporaryDirectory() as tmpdir:
            cert_path = os.path.join(tmpdir, 'cert.pem')
            with open(cert_path, 'wb') as f:
                f.write(pem)
            self.assertEqual(mfc.extract_cn_from_cert(cert_path), 'O=migasfree')

    def test_extract_cn_file_not_found(self):
        self.assertIsNone(mfc.extract_cn_from_cert('non_existent.pem'))
        self.assertIsNone(mfc.extract_cn_from_cert(''))

    def test_extract_cn_invalid_pem(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            cert_path = os.path.join(tmpdir, 'cert.pem')
            with open(cert_path, 'wb') as f:
                f.write(b'not a valid certificate')
            self.assertIsNone(mfc.extract_cn_from_cert(cert_path))


if __name__ == '__main__':
    unittest.main()
