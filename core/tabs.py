"Deterministic six-string fingering and sixteenth-note tab exporters."

import xml.etree.ElementTree as ET
from collections import defaultdict
from functools import lru_cache

TUNINGS = {
    "standard": (40, 45, 50, 55, 59, 64),
    "drop-d": (38, 45, 50, 55, 59, 64),
    "half-down": (39, 44, 49, 54, 58, 63),
}
NAMES = "C C# D D# E F F# G G# A A# B".split()


@lru_cache(maxsize=1024)
def positions(chord, opens):
    states = [()]
    for midi in chord:
        options = [
            (i, midi - base) for i, base in enumerate(opens) if 0 <= midi - base <= 24
        ]
        if not options:
            continue
        extended = []
        for state in states:
            for string, fret in options:
                if any(s == string for s, _ in state):
                    continue
                candidate = state + ((string, fret),)
                fingers = [v for _, v in candidate if v]
                if fingers and max(fingers) - min(fingers) > 5:
                    continue
                extended.append(candidate)
        if extended:
            states = extended
    return tuple(sorted(set(states)))


def hand(state):
    frets = [f for _, f in state if f]
    return min(frets, default=0)


def penalty(state):
    low = hand(state)
    return (
        2 * (max((f for _, f in state), default=0) - low)
        + sum(f for _, f in state) * 0.08
    )


def movement(before, after):
    a, b = hand(before), hand(after)
    jump = abs(a - b) if a and b else 0
    return jump * 1.6 + 0.45 * abs(before[0][0] - after[0][0])


def solve(events, bpm, tuning="standard", capo=0):
    if not 0 <= capo <= 7 or bpm <= 0:
        raise ValueError("Invalid capo or tempo")
    opens = tuple(note + capo for note in TUNINGS[tuning])
    grouped = defaultdict(set)
    for time, note in events:
        grouped[max(0, round(time * bpm / 15))].add(int(note))
    costs = {}
    links = []
    for tick, notes in sorted(grouped.items()):
        states = positions(tuple(sorted(notes)[:6]), opens)
        if not states[0]:
            continue
        next_cost = {}
        back = {}
        for state in states:
            cost, prior = min(
                ((cost + movement(prev, state), prev) for prev, cost in costs.items()),
                default=(0, None),
            )
            next_cost[state] = cost + penalty(state)
            back[state] = prior
        costs = next_cost
        links.append((tick, back))
    if not costs:
        return {}
    state = min(costs, key=costs.get)
    result = {}
    for tick, back in reversed(links):
        result[tick] = state
        state = back[state]
    return dict(sorted(result.items()))


def bars(notes, tuning):
    rows = []
    for start in range(0, max(notes, default=0) + 1, 16):
        lines = []
        for string in range(5, -1, -1):
            label = NAMES[TUNINGS[tuning][string] % 12].ljust(2)
            cells = [
                str(dict(notes.get(i, ())).get(string, "-")).rjust(2, "-")
                for i in range(start, start + 16)
            ]
            lines.append(label + "|" + "".join(cells) + "|")
        rows.append("\n".join(lines))
    return rows


def pitch(el, midi, prefix=""):
    name = NAMES[midi % 12]
    ET.SubElement(el, prefix + "step").text = name[0]
    if len(name) > 1:
        ET.SubElement(el, prefix + "alter").text = "1"
    ET.SubElement(el, prefix + "octave").text = str(midi // 12 - 1)


def musicxml(notes, bpm, tuning, capo):
    E = ET.SubElement
    root = ET.Element("score-partwise", version="4.0")
    score = E(E(root, "part-list"), "score-part", id="P1")
    E(score, "part-name").text = "Guitar"
    part = E(root, "part", id="P1")
    for start in range(0, max(notes, default=0) + 1, 16):
        m = E(part, "measure", number=str(start // 16 + 1))
        if not start:
            attr = E(m, "attributes")
            E(attr, "divisions").text = "4"
            time = E(attr, "time")
            E(time, "beats").text = "4"
            E(time, "beat-type").text = "4"
            clef = E(attr, "clef")
            E(clef, "sign").text = "TAB"
            E(clef, "line").text = "5"
            staff = E(attr, "staff-details")
            E(staff, "staff-lines").text = "6"
            for line, base in enumerate(TUNINGS[tuning], 1):
                pitch(E(staff, "staff-tuning", line=str(line)), base, "tuning-")
            E(staff, "capo").text = str(capo)
            E(m, "sound", tempo=str(bpm))
        for tick in range(start, start + 16):
            chord = notes.get(tick)
            if not chord:
                n = E(m, "note")
                E(n, "rest")
                E(n, "duration").text = "1"
                E(n, "type").text = "16th"
                continue
            for j, (s, f) in enumerate(chord):
                n = E(m, "note")
                if j:
                    E(n, "chord")
                pitch(E(n, "pitch"), TUNINGS[tuning][s] + capo + f)
                E(n, "duration").text = "1"
                E(n, "type").text = "16th"
                tech = E(E(n, "notations"), "technical")
                E(tech, "string").text = str(6 - s)
                E(tech, "fret").text = str(f)
    return ET.tostring(root, encoding="utf-8", xml_declaration=True)
