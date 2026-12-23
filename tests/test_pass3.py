import io, wave, math, struct, xml.etree.ElementTree as ET
import pytest
from core.tabs import solve, bars, TUNINGS, musicxml
from test_pass1 import client as client
from test_pass1 import run, INSTALLED


@pytest.mark.parametrize("tuning", TUNINGS)
@pytest.mark.parametrize("capo", [0, 3, 7])
def test_tab(tuning, capo):
    pitches = [base + capo for base in TUNINGS[tuning]]
    events = [(0, x) for x in pitches] + [(2, pitches[0] + 2)]
    notes = solve(events, 120, tuning, capo)
    assert notes == solve(list(reversed(events)), 120, tuning, capo)
    assert notes[0] == tuple((i, 0) for i in range(6))
    assert notes[16] == ((0, 2),)
    assert len(bars(notes, tuning)) == 2
    root = ET.fromstring(musicxml(notes, 120, tuning, capo))
    assert root.findtext(".//capo") == str(capo)
    assert len(root.findall(".//technical")) == 7
    assert root.find(".//sound").get("tempo") == "120"


def tone():
    buf = io.BytesIO()
    with wave.open(buf, "wb") as f:
        f.setparams((1, 2, 44100, 0, "NONE", "NONE"))
        f.writeframes(
            b"".join(
                struct.pack("<h", int(20000 * math.sin(2 * math.pi * 220 * t / 44100)))
                for t in range(88200)
            )
        )
    return buf.getvalue()


@pytest.mark.skipif(not INSTALLED.get("ffmpeg"), reason="requires ffmpeg")
def test_recording(client):
    job, files = run(
        client, "guitar", [("sample.wav", tone())], {"separate": False, "tempo": 110}
    )
    assert job["data"]["studio"]["tracks"] == ["mix"]
    assert (
        b"110 BPM" in files[0]
        and ET.fromstring(files[1]).find(".//technical") is not None
        and len(files[2]) > 1000
    )
