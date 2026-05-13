"""
cert_manager.py — mTLS Certificate Authority and Client Certificate Generator
Creates a self-signed Root CA and issues client certificates for agent nodes.
Agents present these certificates when connecting to TaskMaster to prove identity.

Usage:
    python cert_manager.py                    # Generate CA + default agent cert
    python cert_manager.py agent-gpu-node-1   # Generate cert for a specific agent
"""

import os
import sys
import datetime
from datetime import timezone
from cryptography import x509
from cryptography.x509.oid import NameOID
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives import serialization

# Define certificate paths relative to this script's directory
CERTS_DIR = os.path.join(os.path.dirname(__file__), "certs")
CA_KEY_PATH = os.path.join(CERTS_DIR, "ca.key")
CA_CERT_PATH = os.path.join(CERTS_DIR, "ca.crt")
SERVER_KEY_PATH = os.path.join(CERTS_DIR, "server.key")
SERVER_CERT_PATH = os.path.join(CERTS_DIR, "server.crt")


def ensure_certs_dir():
    """Ensure the certificates directory exists."""
    if not os.path.exists(CERTS_DIR):
        os.makedirs(CERTS_DIR)


def generate_ca():
    """Generates a Root Certificate Authority (CA) if it doesn't exist."""
    ensure_certs_dir()

    # Skip if CA already exists
    if os.path.exists(CA_KEY_PATH) and os.path.exists(CA_CERT_PATH):
        print("CA already exists. Skipping generation.")
        return

    print("Generating Root CA...")

    # Generate a 4096-bit RSA private key for the CA
    ca_private_key = rsa.generate_private_key(
        public_exponent=65537,
        key_size=4096,
    )

    # Save the CA private key to disk (unencrypted for automated use)
    with open(CA_KEY_PATH, "wb") as key_file:
        key_file.write(ca_private_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.TraditionalOpenSSL,
            encryption_algorithm=serialization.NoEncryption()
        ))

    # Build the self-signed CA certificate (valid for 10 years)
    subject = issuer = x509.Name([
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "TaskMaster"),
        x509.NameAttribute(NameOID.COMMON_NAME, "TaskMaster Root CA"),
    ])

    now = datetime.datetime.now(timezone.utc)
    ca_cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer)
        .public_key(ca_private_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now)
        .not_valid_after(now + datetime.timedelta(days=3650))
        .add_extension(
            x509.BasicConstraints(ca=True, path_length=None),
            critical=True,
        )
        .sign(ca_private_key, hashes.SHA256())
    )

    # Save the CA certificate to disk
    with open(CA_CERT_PATH, "wb") as cert_file:
        cert_file.write(ca_cert.public_bytes(serialization.Encoding.PEM))

    print("Root CA generated successfully.")


def generate_client_cert(client_name: str):
    """
    Generates a client certificate signed by our Root CA.
    Each agent node gets its own certificate identified by client_name.
    """
    # Ensure the CA exists first
    generate_ca()

    client_key_path = os.path.join(CERTS_DIR, f"{client_name}.key")
    client_cert_path = os.path.join(CERTS_DIR, f"{client_name}.crt")

    # Skip if this client's cert already exists
    if os.path.exists(client_key_path) and os.path.exists(client_cert_path):
        print(f"Client certificate for '{client_name}' already exists. Skipping.")
        return

    # Load the CA private key and certificate for signing
    with open(CA_KEY_PATH, "rb") as key_file:
        ca_private_key = serialization.load_pem_private_key(key_file.read(), password=None)
    with open(CA_CERT_PATH, "rb") as cert_file:
        ca_cert = x509.load_pem_x509_certificate(cert_file.read())

    print(f"Generating client certificate for '{client_name}'...")

    # Generate a 2048-bit RSA private key for the client
    client_private_key = rsa.generate_private_key(
        public_exponent=65537,
        key_size=2048,
    )

    # Save the client private key
    with open(client_key_path, "wb") as key_file:
        key_file.write(client_private_key.private_bytes(
            encoding=serialization.Encoding.PEM,
            format=serialization.PrivateFormat.TraditionalOpenSSL,
            encryption_algorithm=serialization.NoEncryption()
        ))

    # Build the client certificate (valid for 1 year, signed by our CA)
    subject = x509.Name([
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "TaskMaster"),
        x509.NameAttribute(NameOID.COMMON_NAME, client_name),
    ])

    now = datetime.datetime.now(timezone.utc)
    client_cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(ca_cert.subject)
        .public_key(client_private_key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now)
        .not_valid_after(now + datetime.timedelta(days=365))
        .sign(ca_private_key, hashes.SHA256())
    )

    # Save the client certificate
    with open(client_cert_path, "wb") as cert_file:
        cert_file.write(client_cert.public_bytes(serialization.Encoding.PEM))

    print(f"Client certificate for '{client_name}' generated successfully.")


if __name__ == "__main__":
    # Generate the CA (idempotent)
    generate_ca()

    # Generate a client cert — either from command line arg or default
    if len(sys.argv) > 1:
        agent_name = sys.argv[1]
    else:
        agent_name = "agent-1"

    generate_client_cert(agent_name)
