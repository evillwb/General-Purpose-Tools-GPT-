package io.github.evillwb.gpthub.media;

import java.io.*;
import java.security.*;
import java.util.regex.*;

/** Only versioned APK basenames from the repository checksum list are accepted. */
final class Release {
  static final String BASE =
      "https://raw.githubusercontent.com/evillwb/General-Purpose-Tools-GPT-/downloads/";
  private static final Pattern LINE =
      Pattern.compile(
          "^([a-f0-9]{64}) "
              + " (GPT-Hub-(([1-9][0-9]{0,3})\\.(0|[1-9][0-9]?)\\.(0|[1-9][0-9]?))\\.apk)$");
  final String filename, version, sha;
  final int code;

  private Release(Matcher line) {
    sha = line.group(1);
    filename = line.group(2);
    version = line.group(3);
    code =
        Integer.parseInt(line.group(4)) * 10000
            + Integer.parseInt(line.group(5)) * 100
            + Integer.parseInt(line.group(6));
  }

  static Release latest(String manifest) throws IOException {
    Release newest = null;
    for (String line : manifest.split("\\r?\\n")) {
      Matcher match = LINE.matcher(line);
      if (!match.matches()) continue;
      Release entry = new Release(match);
      if (newest == null || entry.code > newest.code) newest = entry;
    }
    if (newest == null) throw new IOException();
    return newest;
  }

  void verify(File file) throws Exception {
    MessageDigest digest = MessageDigest.getInstance("SHA-256");
    try (InputStream in = new FileInputStream(file)) {
      byte[] block = new byte[65536];
      for (int n; (n = in.read(block)) != -1; ) digest.update(block, 0, n);
    }
    if (!okio.ByteString.of(digest.digest()).hex().equals(sha)) throw new IOException();
  }
}
