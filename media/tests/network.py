"""Run from media/ with the same JDK and network jars as build.py."""

import hashlib
from pathlib import Path
import subprocess
import sys
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import build

libs = list(build.jars())
json = build.BUILD / "libs/json-20240303.jar"
if not json.exists():
    urllib.request.urlretrieve(
        "https://repo.maven.apache.org/maven2/org/json/json/20240303/json-20240303.jar",
        json,
    )
assert (
    hashlib.sha256(json.read_bytes()).hexdigest()
    == "3cf6cd6892e32e2b4c1c39e0f52f5248a2f5b37646fdfbb79a66b46b618414ed"
)
out = build.BUILD / "testnet"
out.mkdir(exist_ok=True)
cp = ":".join(map(str, [out, json, *libs]))
subprocess.run(
    [
        "java",
        "-m",
        "jdk.compiler/com.sun.tools.javac.Main",
        "-cp",
        cp,
        "-d",
        out,
        "android/WebSource.java",
        "android/Release.java",
        "android/FormatRetry.java",
        "android/LinkReview.java",
        "android/CollectionSource.java",
        "tests/WebSourceTest.java",
    ],
    check=True,
)
subprocess.run(
    ["java", "-ea", "-cp", cp, "io.github.evillwb.gpthub.media.WebSourceTest"],
    check=True,
)
