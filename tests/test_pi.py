import pytest
from pi_worker import validate
from systemd.setup import limits


def test_limits():
    assert limits(3800) == (1536, 4)
    assert limits(1900) == (768, 2)
    assert limits(900) == (384, 1)


def test_worker_validation(tmp_path):
    d = tmp_path / ("a" * 32)
    d.mkdir()
    f = d / ("b" * 32 + ".wav")
    f.touch()
    out = "c" * 32 + ".json"
    request = ["transcribe", d.name, f.name, out]
    assert validate(request, tmp_path, {"transcribe"})[1] == [f, d / out]
    for bad in [
        request[:3] + ["../out.json"],
        ["separate", *request[1:]],
        ["transcribe", "..", f.name, out],
        request[:3] + [f.name],
    ]:
        with pytest.raises(ValueError):
            validate(bad, tmp_path, {"transcribe"})
