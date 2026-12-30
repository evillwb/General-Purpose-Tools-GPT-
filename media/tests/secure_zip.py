"""Verify Java AES ZIPs with a separate reader and exercise authenticated extraction."""

import os
import subprocess
from pathlib import Path

import pyzipper

root = Path(__file__).resolve().parents[1]
out = root / ".build/testzip"
out.mkdir(parents=True, exist_ok=True)
jar = root / ".build/libs/zip4j-2.12.0.jar"
password = b"Personal files 42!"
for name, path in [("external", "extra/Example.txt"), ("invalid", "../bad.txt")]:
    with pyzipper.AESZipFile(
        out / (name + ".zip"), "w", encryption=pyzipper.WZ_AES
    ) as archive:
        archive.setpassword(password)
        for entry in ["example.txt", path]:
            archive.writestr(entry, bytes(300000))
damaged = bytearray((out / "external.zip").read_bytes())
damaged[450000] ^= 1
(out / "damaged.zip").write_bytes(damaged)
subprocess.run(
    [
        "java",
        "-m",
        "jdk.compiler/com.sun.tools.javac.Main",
        "-cp",
        jar,
        "-d",
        out,
        "android/DocumentFiles.java",
        "android/SecureZip.java",
        "tests/SecureZipTest.java",
    ],
    cwd=root,
    check=True,
)
subprocess.run(
    [
        "java",
        "-ea",
        "-cp",
        os.pathsep.join(map(str, [out, jar])),
        "io.github.evillwb.gpthub.media.SecureZipTest",
    ],
    cwd=out,
    check=True,
)
with pyzipper.AESZipFile(out / "test.zip") as archive:
    assert len(archive.infolist()) == 2
    for entry in archive.infolist():
        assert entry.wz_aes_strength == 3
        assert archive.read(entry, pwd=password) == bytes(300000)
print("Independent AES-256 ZIP reader passed.")
