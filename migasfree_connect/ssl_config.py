"""TLS/mTLS configuration and HTTP SSL compatibility adapter."""

import logging
import os
import ssl
from typing import Any, Optional

import requests.adapters

logger = logging.getLogger(__name__)


def to_bool(value: Any, default: bool = True) -> bool:
    """Safely converts configuration values (bool, int, str) to bool."""
    if isinstance(value, bool):
        return value
    if isinstance(value, int):
        return value != 0
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized in ('1', 'true', 'yes', 'on'):
            return True
        if normalized in ('0', 'false', 'no', 'off'):
            return False
    return default


def disable_strict_x509_flags(context: ssl.SSLContext) -> None:
    """Relaxes RFC 5280 strict verification flags for legacy/internal CAs (Python 3.13+)."""
    if hasattr(ssl, 'VERIFY_X509_STRICT'):
        context.verify_flags &= ~ssl.VERIFY_X509_STRICT
    if hasattr(ssl, 'VERIFY_X509_PARTIAL_CHAIN'):
        context.verify_flags &= ~ssl.VERIFY_X509_PARTIAL_CHAIN


def build_tls_context(
    verify_hostname: bool = True,
    ca_file: str = '',
    ca_enabled: bool = False,
    cert_file: str = '',
    key_file: str = '',
    client_cert_enabled: bool = False,
) -> ssl.SSLContext:
    """Builds a TLS 1.2+ SSLContext with explicit Verify_Hostname and strict CA pinning."""
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    disable_strict_x509_flags(ctx)
    ctx.check_hostname = verify_hostname

    if verify_hostname:
        ctx.verify_mode = ssl.CERT_REQUIRED
        try:
            ctx.load_default_certs(ssl.Purpose.SERVER_AUTH)
        except Exception as e:
            logger.warning(f'Failed to load system default CA certificates: {e}')
        if ca_enabled:
            ctx.load_verify_locations(cafile=ca_file)
    elif ca_enabled:
        # Do NOT load OS public CAs when check_hostname=False; pin strictly to the Migasfree CA
        ctx.verify_mode = ssl.CERT_REQUIRED
        ctx.load_verify_locations(cafile=ca_file)
    else:
        raise ValueError(
            'TLS hostname verification is disabled (Verify_Hostname=False) without a valid CA certificate (ca_file).'
        )

    if client_cert_enabled:
        ctx.load_cert_chain(certfile=cert_file, keyfile=key_file)
        logger.info('SSL mode: mTLS (client certificate loaded)')
    else:
        logger.info('SSL mode: standard TLS (no client certificate)')

    return ctx


class StrictSSLCompatAdapter(requests.adapters.HTTPAdapter):
    """Custom HTTPAdapter that enforces TLS 1.2+, Verify_Hostname, and CA pinning on Python 3.13+."""

    def __init__(
        self,
        *args: Any,
        verify_hostname: bool = True,
        ca_file: Optional[str] = None,
        cert_file: Optional[str] = None,
        key_file: Optional[str] = None,
        **kwargs: Any,
    ) -> None:
        self.verify_hostname = verify_hostname
        self.ca_file = ca_file or ''
        self.cert_file = cert_file or ''
        self.key_file = key_file or ''
        super().__init__(*args, **kwargs)

    def _build_ssl_context(self) -> ssl.SSLContext:
        ca_enabled = bool(self.ca_file and os.path.isfile(self.ca_file))
        has_cert = bool(self.cert_file and os.path.isfile(self.cert_file))
        has_key = bool(self.key_file and os.path.isfile(self.key_file))
        if has_cert != has_key:
            raise FileNotFoundError(
                f'Incomplete mTLS client credentials: cert exists={has_cert}, key exists={has_key}.'
            )
        client_cert_enabled = has_cert and has_key
        return build_tls_context(
            verify_hostname=self.verify_hostname,
            ca_file=self.ca_file,
            ca_enabled=ca_enabled,
            cert_file=self.cert_file,
            key_file=self.key_file,
            client_cert_enabled=client_cert_enabled,
        )

    def init_poolmanager(self, connections: int, maxsize: int, block: bool = False, **kwargs: Any) -> Any:
        kwargs['ssl_context'] = self._build_ssl_context()
        if not self.verify_hostname:
            kwargs['assert_hostname'] = False
        return super().init_poolmanager(connections, maxsize, block=block, **kwargs)

    def proxy_manager_for(self, proxy: str, **kwargs: Any) -> Any:
        kwargs['ssl_context'] = self._build_ssl_context()
        if not self.verify_hostname:
            kwargs['assert_hostname'] = False
        if proxy.lower().startswith('https://'):
            ca_enabled = bool(self.ca_file and os.path.isfile(self.ca_file))
            kwargs.setdefault(
                'proxy_ssl_context',
                build_tls_context(verify_hostname=True, ca_file=self.ca_file, ca_enabled=ca_enabled),
            )
        return super().proxy_manager_for(proxy, **kwargs)

    def cert_verify(self, conn: Any, url: str, verify: Any, cert: Any) -> None:
        super().cert_verify(conn, url, verify, cert)
        if not self.verify_hostname:
            # urllib3 runs _match_hostname unless assert_hostname is explicitly False
            conn.assert_hostname = False
        # Avoid mutating the shared SSLContext per request when credentials were already loaded
        if self.ca_file and verify == self.ca_file:
            conn.ca_certs = None
            conn.ca_cert_dir = None
        if self.cert_file and self.key_file and cert == (self.cert_file, self.key_file):
            conn.cert_file = None
            conn.key_file = None


class SSLConfig:
    """SSL/mTLS configuration with configurable hostname verification and CA/cert decoupling."""

    def __init__(
        self,
        key_file: Optional[str] = None,
        cert_file: Optional[str] = None,
        ca_file: Optional[str] = None,
        verify_hostname: bool = True,
    ) -> None:
        self.key_file = key_file or ''
        self.cert_file = cert_file or ''
        self.ca_file = ca_file or ''
        self.verify_hostname = verify_hostname
        self.ca_enabled = bool(self.ca_file and os.path.isfile(self.ca_file))
        has_cert = bool(self.cert_file and os.path.isfile(self.cert_file))
        has_key = bool(self.key_file and os.path.isfile(self.key_file))
        if has_cert != has_key:
            raise FileNotFoundError(
                f'Incomplete mTLS client credentials: cert exists={has_cert}, key exists={has_key}.'
            )
        self.client_cert_enabled = has_cert and has_key
        # mTLS requires both server CA and client cert/key files on disk
        self.mtls_enabled = self.ca_enabled and self.client_cert_enabled
        self.context = self._create_context()

    def __repr__(self) -> str:
        return (
            f'SSLConfig(verify_hostname={self.verify_hostname!r}, '
            f'ca_enabled={self.ca_enabled!r}, mtls_enabled={self.mtls_enabled!r})'
        )

    def _create_context(self) -> ssl.SSLContext:
        """Creates SSL context with safe defaults and explicit Verify_Hostname support."""
        if not self.verify_hostname:
            logger.warning(
                'TLS hostname verification is disabled (Verify_Hostname=False). '
                'Connection is vulnerable to MITM attacks unless restricted to a trusted private CA.'
            )
        return build_tls_context(
            verify_hostname=self.verify_hostname,
            ca_file=self.ca_file,
            ca_enabled=self.ca_enabled,
            cert_file=self.cert_file,
            key_file=self.key_file,
            client_cert_enabled=self.client_cert_enabled,
        )
