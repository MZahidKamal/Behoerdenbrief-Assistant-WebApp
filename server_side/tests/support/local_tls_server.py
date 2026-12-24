"""A real HTTPS server on this computer, with test certificates of its own.

The certificates and keys are made new for each test and are worth nothing.
"""

import asyncio
import ssl
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.serialization import (
    Encoding,
    NoEncryption,
    PrivateFormat,
)
from cryptography.x509.oid import NameOID


@dataclass(frozen=True)
class TestCertificates:
    """The files of one test certificate.

    Attributes:
        authority_path: The certificate that a client must trust.
        server_path: The certificate of the server with its private key.
    """

    # pytest would look for tests in a class with this name.
    __test__ = False

    authority_path: Path
    server_path: Path


def _build_name(common_name: str) -> x509.Name:
    return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, common_name)])


def create_test_certificates(folder: Path, host: str) -> TestCertificates:
    """Create a certificate authority and a server certificate for one host.

    Args:
        folder: Where the files are saved, for example `tmp_path`.
        host: The only name in the server certificate.

    Returns:
        The paths of the files.
    """
    authority_key = ec.generate_private_key(ec.SECP256R1())
    server_key = ec.generate_private_key(ec.SECP256R1())
    authority_name = _build_name("Invented Test Authority")
    start = datetime.now(UTC) - timedelta(days=1)
    authority_key_id = x509.SubjectKeyIdentifier.from_public_key(
        authority_key.public_key()
    )

    # The authority signs itself. Python checks all these extensions.
    authority_certificate = (
        x509.CertificateBuilder()
        .subject_name(authority_name)
        .issuer_name(authority_name)
        .public_key(authority_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(start)
        .not_valid_after(start + timedelta(days=3))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=True,
                crl_sign=True,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(authority_key_id, critical=False)
        .sign(authority_key, hashes.SHA256())
    )
    server_certificate = (
        x509.CertificateBuilder()
        .subject_name(_build_name(host))
        .issuer_name(authority_name)
        .public_key(server_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(start)
        .not_valid_after(start + timedelta(days=3))
        .add_extension(
            x509.SubjectAlternativeName([x509.DNSName(host)]), critical=False
        )
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_subject_key_identifier(
                authority_key_id
            ),
            critical=False,
        )
        .sign(authority_key, hashes.SHA256())
    )

    certificates = TestCertificates(folder / "authority.pem", folder / "server.pem")
    certificates.authority_path.write_bytes(
        authority_certificate.public_bytes(Encoding.PEM)
    )
    certificates.server_path.write_bytes(
        server_key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption())
        + server_certificate.public_bytes(Encoding.PEM)
    )
    return certificates


@dataclass
class LocalTlsServer:
    """The running server.

    Attributes:
        port: The port on 127.0.0.1.
        requests: The first lines and headers of all requests.
    """

    port: int
    requests: list[str]


@asynccontextmanager
async def run_local_tls_server(
    certificates: TestCertificates,
) -> AsyncIterator[LocalTlsServer]:
    """Run a server that answers `/page` with a page and all else with 404.

    Args:
        certificates: The certificate that the server shows.

    Yields:
        The server.
    """
    requests: list[str] = []

    async def answer_request(
        reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        request = (await reader.readuntil(b"\r\n\r\n")).decode("ascii")
        requests.append(request)
        status = "200 OK" if request.startswith("GET /page ") else "404 Not Found"
        writer.write(
            f"HTTP/1.1 {status}\r\nContent-Type: text/html\r\n"
            "Connection: close\r\n\r\n<html>real</html>".encode("ascii")
        )
        await writer.drain()
        writer.close()

    tls_context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    tls_context.load_cert_chain(certificates.server_path)
    server = await asyncio.start_server(answer_request, "127.0.0.1", 0, ssl=tls_context)
    async with server:
        yield LocalTlsServer(server.sockets[0].getsockname()[1], requests)
