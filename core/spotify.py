"""Read playlist metadata from Exportify or Spotify's fixed HTTPS endpoints."""

import csv
import io
import json
import re
import unicodedata
from html.parser import HTMLParser

import httpx
from fastapi import HTTPException

MAX_TRACKS = 3000


def spotify_id(url):
    match = re.fullmatch(
        r"https://open\.spotify\.com/(?:intl-[a-z]{2}/)?playlist/([a-zA-Z0-9]{22})/?(?:\?[A-Za-z0-9_.~%=&-]{1,512})?",
        url,
    )
    if not match:
        raise HTTPException(422, "Paste a Spotify playlist URL.")
    return match[1]


def normalized(text):
    return "".join(
        c for c in unicodedata.normalize("NFKD", text.casefold()) if c.isalnum()
    )


def score(track, candidate):
    title = candidate["title"]
    value = 60 if normalized(track["title"]) in normalized(title) else 0
    if normalized(track["artist"]) in normalized(
        candidate.get("artist", "") + " " + title
    ):
        value += 30
    for word in ("live", "cover", "remix"):
        if re.search(rf"\b{word}\b", title, re.IGNORECASE) and not re.search(
            rf"\b{word}\b", track["title"], re.IGNORECASE
        ):
            value -= 45
    seconds = candidate.get("duration_sec", 0)
    if seconds and track["duration_sec"]:
        value -= abs(seconds - track["duration_sec"]) * 4
    return value


def track(title, artist, album, ms):
    try:
        seconds = int(ms or 0) / 1000
    except (ValueError, TypeError):
        seconds = 0
    return dict(
        title=str(title or "").strip()[:512],
        artist=str(artist or "").strip()[:512],
        album=str(album or "").strip()[:512],
        duration_sec=seconds if 0 < seconds <= 86400 else 0,
    )


def exportify(raw):
    try:
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig")), strict=True)
        if not {"Track Name", "Artist Name(s)"}.issubset(reader.fieldnames or []):
            raise ValueError
        rows = []
        for row in reader:
            if len(rows) >= MAX_TRACKS:
                raise HTTPException(413, "Limit playlists to 3,000 tracks.")
            rows.append(
                track(
                    row["Track Name"],
                    row["Artist Name(s)"],
                    row.get("Album Name"),
                    row.get("Duration (ms)"),
                )
            )
        return rows
    except (ValueError, csv.Error) as exc:
        raise HTTPException(422, "Choose a UTF-8 Exportify CSV.") from exc


class Embed(HTMLParser):
    active = False
    data = ""

    def handle_starttag(self, tag, attrs):
        self.active = tag == "script" and dict(attrs).get("id") == "__NEXT_DATA__"

    def handle_data(self, data):
        if self.active:
            self.data += data

    def handle_endtag(self, tag):
        if tag == "script":
            self.active = False


def metadata(data, rows):
    images = data.get("images") or (data.get("coverArt") or {}).get("sources") or []
    image = images[0]["url"] if images else ""
    if not re.fullmatch(r"https://i\.scdn\.co/image/[a-fA-F0-9]{20,80}", image):
        image = ""
    if not rows:
        raise ValueError
    return {
        "name": (data.get("name") or data.get("title") or "Spotify playlist")[:120],
        "cover": image,
        "tracks": rows,
    }


async def preview_url(url, settings):
    key = spotify_id(url)
    try:
        async with httpx.AsyncClient(timeout=10, follow_redirects=False) as client:
            token = settings["spotify_access_token"]
            if (
                not token
                and settings["spotify_client_id"]
                and settings["spotify_client_secret"]
            ):
                auth = (
                    settings["spotify_client_id"],
                    settings["spotify_client_secret"],
                )
                response = await client.post(
                    "https://accounts.spotify.com/api/token",
                    auth=auth,
                    data={"grant_type": "client_credentials"},
                )
                token = (
                    response.json().get("access_token")
                    if response.status_code == 200
                    else None
                )
            if token:
                base = "https://api.spotify.com/v1/playlists/" + key
                headers = {"Authorization": "Bearer " + token}
                response = await client.get(base, headers=headers)
                if response.status_code == 200:
                    data = response.json()
                    path = "items" if "items" in data else "tracks"
                    page = data[path]
                    rows = []
                    while True:
                        items = page["items"]
                        for item in items:
                            song = item.get("track") or item.get("item") or {}
                            rows.append(
                                track(
                                    song.get("name"),
                                    ", ".join(
                                        a["name"] for a in song.get("artists", [])
                                    ),
                                    (song.get("album") or {}).get("name"),
                                    song.get("duration_ms"),
                                )
                            )
                        if len(rows) > MAX_TRACKS:
                            raise HTTPException(413, "Limit playlists to 3,000 tracks.")
                        if not page.get("next") or not items:
                            break
                        response = await client.get(
                            base + "/" + path,
                            headers=headers,
                            params={"offset": len(rows), "limit": 50},
                        )
                        response.raise_for_status()
                        page = response.json()
                    return metadata(data, rows)
            response = await client.get(
                "https://open.spotify.com/embed/playlist/" + key
            )
            response.raise_for_status()
            parser = Embed()
            parser.feed(response.text)
            data = json.loads(parser.data)["props"]["pageProps"]["state"]["data"][
                "entity"
            ]
            result = metadata(
                data,
                [
                    track(
                        t.get("title"),
                        t.get("subtitle"),
                        t.get("album"),
                        t.get("duration"),
                    )
                    for t in data["trackList"][:MAX_TRACKS]
                ],
            )
            result["notice"] = (
                "Spotify may limit public previews. Use Exportify CSV for the complete list."
            )
            return result
    except (
        httpx.HTTPError,
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        AttributeError,
    ) as exc:
        raise HTTPException(
            422, "Playlist unavailable. Check Spotify access or use an Exportify CSV."
        ) from exc
