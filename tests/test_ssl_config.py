import os
import ssl
import sys
import tempfile
import unittest
from unittest.mock import MagicMock, patch

current_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(current_dir)
sys.path.insert(0, project_root)

from migasfree_connect.ssl_config import (  # noqa: E402
    SSLConfig,
    StrictSSLCompatAdapter,
    build_tls_context,
    to_bool,
)


class TestToBool(unittest.TestCase):
    def test_values(self):
        self.assertTrue(to_bool(True))
        self.assertFalse(to_bool(False))
        self.assertTrue(to_bool(1))
        self.assertFalse(to_bool(0))
        self.assertTrue(to_bool('true'))
        self.assertTrue(to_bool('YES'))
        self.assertFalse(to_bool('false'))
        self.assertFalse(to_bool('0'))
        self.assertTrue(to_bool('unknown', default=True))
        self.assertFalse(to_bool('unknown', default=False))


class TestBuildTlsContext(unittest.TestCase):
    def test_default_verify_hostname_true_no_ca_uses_system_trust(self):
        ctx = build_tls_context(verify_hostname=True, ca_enabled=False)
        self.assertEqual(ctx.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(ctx.check_hostname)
        self.assertEqual(ctx.minimum_version, ssl.TLSVersion.TLSv1_2)

    @patch.object(ssl.SSLContext, 'load_verify_locations')
    @patch.object(ssl.SSLContext, 'load_default_certs')
    def test_verify_hostname_true_with_ca_loads_both(self, mock_default, mock_verify):
        ctx = build_tls_context(verify_hostname=True, ca_file='/fake/ca.pem', ca_enabled=True)
        self.assertEqual(ctx.verify_mode, ssl.CERT_REQUIRED)
        self.assertTrue(ctx.check_hostname)
        mock_default.assert_called_once_with(ssl.Purpose.SERVER_AUTH)
        mock_verify.assert_called_once_with(cafile='/fake/ca.pem')

    @patch.object(ssl.SSLContext, 'load_verify_locations')
    @patch.object(ssl.SSLContext, 'load_default_certs')
    def test_verify_hostname_false_with_ca_pins_strictly_to_ca(self, mock_default, mock_verify):
        ctx = build_tls_context(verify_hostname=False, ca_file='/fake/ca.pem', ca_enabled=True)
        self.assertEqual(ctx.verify_mode, ssl.CERT_REQUIRED)
        self.assertFalse(ctx.check_hostname)
        mock_default.assert_not_called()
        mock_verify.assert_called_once_with(cafile='/fake/ca.pem')

    def test_verify_hostname_false_without_ca_fails_closed(self):
        with self.assertRaises(ValueError):
            build_tls_context(verify_hostname=False, ca_enabled=False)


class TestSSLConfig(unittest.TestCase):
    def test_incomplete_mtls_credentials_raises(self):
        with (
            tempfile.NamedTemporaryFile() as cert_tmp,
            self.assertRaises(FileNotFoundError),
        ):
            SSLConfig(cert_file=cert_tmp.name, key_file='/nonexistent/key.pem', verify_hostname=True)

    @patch.object(ssl.SSLContext, 'load_cert_chain')
    @patch.object(ssl.SSLContext, 'load_verify_locations')
    def test_mtls_enabled_with_ca_and_client_certs(self, mock_verify, mock_chain):
        with (
            tempfile.NamedTemporaryFile() as ca_tmp,
            tempfile.NamedTemporaryFile() as cert_tmp,
            tempfile.NamedTemporaryFile() as key_tmp,
        ):
            cfg = SSLConfig(
                key_file=key_tmp.name,
                cert_file=cert_tmp.name,
                ca_file=ca_tmp.name,
                verify_hostname=False,
            )
            self.assertTrue(cfg.ca_enabled)
            self.assertTrue(cfg.client_cert_enabled)
            self.assertTrue(cfg.mtls_enabled)
            self.assertFalse(cfg.context.check_hostname)
            self.assertEqual(cfg.context.verify_mode, ssl.CERT_REQUIRED)
            mock_verify.assert_called_once_with(cafile=ca_tmp.name)
            mock_chain.assert_called_once_with(certfile=cert_tmp.name, keyfile=key_tmp.name)
            self.assertIn('SSLConfig(', repr(cfg))


class TestStrictSSLCompatAdapter(unittest.TestCase):
    def test_adapter_fails_closed_when_verify_hostname_false_without_ca(self):
        with self.assertRaises(ValueError):
            StrictSSLCompatAdapter(verify_hostname=False, ca_file=None)

    @patch.object(ssl.SSLContext, 'load_verify_locations')
    def test_adapter_cert_verify_sets_assert_hostname_false(self, _mock_verify):
        with tempfile.NamedTemporaryFile() as ca_tmp:
            adapter = StrictSSLCompatAdapter(verify_hostname=False, ca_file=ca_tmp.name)
            conn = MagicMock()
            adapter.cert_verify(conn, 'https://manager.example.com', verify=ca_tmp.name, cert=None)
            self.assertFalse(conn.assert_hostname)
            self.assertIsNone(conn.ca_certs)
            self.assertIsNone(conn.ca_cert_dir)


if __name__ == '__main__':
    unittest.main()
