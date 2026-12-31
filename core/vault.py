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
