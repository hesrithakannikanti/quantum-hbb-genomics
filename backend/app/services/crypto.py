import base64
import hashlib

from cryptography.fernet import Fernet, InvalidToken


class CryptoError(Exception):
    """Raised when encrypting or decrypting stored credentials fails."""


def _build_fernet(raw_key: str) -> Fernet:
    cleaned = raw_key.strip()
    if not cleaned:
        raise CryptoError(
            "CREDENTIALS_ENCRYPTION_KEY is not configured in backend/.env."
        )
    try:
        return Fernet(cleaned.encode("utf-8"))
    except (ValueError, TypeError):
        derived = base64.urlsafe_b64encode(
            hashlib.sha256(cleaned.encode("utf-8")).digest()
        )
        return Fernet(derived)


def encrypt_secret(plaintext: str, raw_key: str) -> str:
    fernet = _build_fernet(raw_key)
    return fernet.encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret(ciphertext: str, raw_key: str) -> str:
    fernet = _build_fernet(raw_key)
    try:
        return fernet.decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise CryptoError(
            "Could not decrypt stored quantum credentials. Re-save them in Settings."
        ) from exc


def mask_secret_hint(secret: str) -> str:
    cleaned = secret.strip()
    if len(cleaned) <= 4:
        return "••••"
    return f"••••{cleaned[-4:]}"
