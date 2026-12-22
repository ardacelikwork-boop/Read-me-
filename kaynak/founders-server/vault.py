"""V9.0 authenticated encryption for backups and login secrets: AES-256-GCM from the `cryptography` package.

This is the only third-party package the server uses (requirements.txt). There is no home-made fallback: without the
package or without a proper key the caller gets VaultError and nothing is written unencrypted."""
import base64
import hashlib
import os


class VaultError(Exception):
    pass


def _aes(key):
    try:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    except ImportError as e:
        raise VaultError("package missing: pip install -r requirements.txt") from e
    if not isinstance(key, bytes) or len(key) != 32:
        raise VaultError("a 32-byte key is needed")
    return AESGCM(key)


def new_key():
    """A new random key as text, for the secret manager or a password manager. Never store it next to a backup."""
    return base64.b64encode(os.urandom(32)).decode()


def load_key(value):
    try:
        key = base64.b64decode((value or "").strip(), validate=True)
    except ValueError as e:
        raise VaultError("the key must be base64 text") from e
    if len(key) != 32:
        raise VaultError("the key must be 32 random bytes in base64")
    return key


def key_id(key):
    """Short fingerprint: says which key opens a file without revealing the key."""
    return hashlib.sha256(b"ardora-key-id:" + key).hexdigest()[:12]


def seal(key, data, label):
    """nonce + ciphertext + tag. `label` is bound to the data: a blob sealed for one use can't be opened as another."""
    nonce = os.urandom(12)
    return nonce + _aes(key).encrypt(nonce, data, label.encode())


def unseal(key, blob, label):
    from cryptography.exceptions import InvalidTag
    try:
        return _aes(key).decrypt(blob[:12], blob[12:], label.encode())
    except (InvalidTag, ValueError) as e:
        raise VaultError("wrong key or damaged data") from e
