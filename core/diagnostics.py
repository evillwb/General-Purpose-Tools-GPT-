import re


async def tail(stream):
    data = b""
    while block := await stream.read(8192):
        data = (data + block)[-4096:]
    return data.decode("utf8", "replace")


def clean(value):
    text = re.sub(r"\x1b\[[0-9;]*[a-zA-Z]", "", str(value))
    text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)
    text = re.sub(r"(?i)https?://\S+|(?:[a-z]:[\\/]|/)[^\s]+", "[location]", text)
    text = re.sub(
        r"(?i)(?:authorization|bearer|cookie|token|password|api[_ -]?key|secret)\b.*|sk-[\w-]+",
        "[redacted]",
        text,
    )
    return "\n".join(
        " ".join(line.split())[:200] for line in text.splitlines() if line.strip()
    )[-4096:]
