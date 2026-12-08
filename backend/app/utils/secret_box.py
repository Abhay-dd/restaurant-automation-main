"""Encryption at rest for stored secrets (the chain's WhatsApp API key).

AES-256-GCM. The key is DATA_ENCRYPTION_KEY (base64, 32 bytes) if set, otherwise derived from JWT_SECRET with
HKDF. Changing either makes stored keys unreadable: they must be entered again on the WhatsApp page.
Ciphertexts are bound to their owner (associated data), so a row copied to another chain does not decrypt.
"""
import base64
import os

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.config import settings


def _key() -> bytes:
    if settings.DATA_ENCRYPTION_KEY:
        key = base64.b64decode(settings.DATA_ENCRYPTION_KEY)
        if len(key) != 32:
            raise RuntimeError("DATA_ENCRYPTION_KEY must be 32 bytes, base64-encoded")
        return key
    return HKDF(algorithm=hashes.SHA256(), length=32, salt=b"restaurant-platform",
                info=b"stored-secrets-v1").derive(settings.JWT_SECRET.encode())


def encrypt(plaintext: str, owner: bytes) -> bytes:
    nonce = os.urandom(12)
    return nonce + AESGCM(_key()).encrypt(nonce, plaintext.encode(), owner)


def decrypt(blob: bytes, owner: bytes) -> str | None:
    """None when the secret cannot be read (encryption key changed): the caller treats it as not configured."""
    try:
        return AESGCM(_key()).decrypt(blob[:12], blob[12:], owner).decode()
    except (InvalidTag, ValueError):
        return None
