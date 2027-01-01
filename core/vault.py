"""Windows user-scoped DPAPI. Never fall back to plaintext on failure."""

import base64
import ctypes as c


class Blob(c.Structure):
    _fields_ = [("length", c.c_uint32), ("data", c.c_void_p)]


def transform(raw, decrypt=False):
    buf = c.create_string_buffer(raw)
    source = Blob(len(raw), c.cast(buf, c.c_void_p))
    dest = Blob()
    fn = (
        c.windll.crypt32.CryptUnprotectData
        if decrypt
        else c.windll.crypt32.CryptProtectData
    )
    if not fn(c.byref(source), None, None, None, None, 1, c.byref(dest)):
        raise c.WinError()
    try:
        return c.string_at(dest.data, dest.length)
    finally:
        c.windll.kernel32.LocalFree(c.c_void_p(dest.data))


def protect(value):
    return "dpapi:" + base64.b64encode(transform(value.encode())).decode()


def reveal(value):
    return (
        transform(base64.b64decode(value[6:], validate=True), True).decode()
        if value.startswith("dpapi:")
        else value
    )


# Version 1 fixes the KDF cost, salt and nonce lengths. Authenticate the whole header.
MAGIC = b"GPTHUB\x01"


def _key(password, salt):
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    from cryptography.hazmat.primitives.hashes import SHA256

    if not isinstance(password, str) or not 8 <= len(password) <= 1024:
        raise ValueError("Use 8–1024 characters.")
    return PBKDF2HMAC(
        algorithm=SHA256(), length=32, salt=salt, iterations=600000
    ).derive(password.encode())


def encrypt(data, password):
    import os
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM

    salt, nonce = os.urandom(16), os.urandom(12)
    header = MAGIC + salt + nonce
    return header + AESGCM(_key(password, salt)).encrypt(nonce, data, header)


def decrypt(data, password):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from cryptography.exceptions import InvalidTag

    n = len(MAGIC)
    if not data.startswith(MAGIC) or len(data) < n + 44:
        raise ValueError
    try:
        return AESGCM(_key(password, data[n : n + 16])).decrypt(
            data[n + 16 : n + 28], data[n + 28 :], data[: n + 28]
        )
    except InvalidTag as exc:
        raise ValueError from exc
