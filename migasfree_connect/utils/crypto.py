from pathlib import Path
from typing import Optional

from cryptography import x509
from cryptography.x509.oid import NameOID


def extract_cn_from_cert(cert_path: str) -> Optional[str]:
    """Extracts the Common Name (CN) from a PEM X.509 certificate."""
    if not cert_path:
        return None
    path = Path(cert_path)
    if not path.is_file():
        return None
    try:
        cert = x509.load_pem_x509_certificate(path.read_bytes())
        cn_attrs = cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)
        if cn_attrs:
            return str(cn_attrs[0].value).strip()
        if cert.subject:
            return cert.subject.rfc4514_string()
        return None
    except (OSError, ValueError):
        return None
