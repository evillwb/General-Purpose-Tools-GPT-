package io.github.evillwb.gpthub.media;

import java.io.*;
import java.util.*;
import java.util.zip.*;

/** Naming and streaming rules shared by native copies and ZIP archives. */
final class DocumentFiles {
  static final int MAX_FILES = 200;
  static final long PDF_LIMIT = 64L * 1024 * 1024;

  static String name(String raw) {
    String n =
        raw.replaceAll("[\\\\/:*?\"<>|\\p{Cntrl}\\p{Cf}]", "_").replaceAll("^[ .]+|[ .]+$", "");
    if (n.isEmpty()) return "File";
    return n.length() > 100 ? n.substring(0, 76) + "_" + n.substring(n.length() - 20) : n;
  }

  static String unique(String original, String prefix, int index, Set<String> used) {
    String n = name(original);
    int i = n.lastIndexOf('.');
    String ext = i > 0 ? n.substring(i) : "";
    String base =
        prefix.isEmpty()
            ? n.substring(0, n.length() - ext.length())
            : name(prefix) + "-" + String.format(Locale.ROOT, "%03d", index);
    String file = base + ext;
    for (int j = 2; !used.add(file.toLowerCase(Locale.ROOT)); j++)
      file = base + " (" + j + ")" + ext;
    return file;
  }

  interface Check {
    void run() throws IOException;
  }

  static void copy(InputStream in, OutputStream out, Check check) throws IOException {
    byte[] buf = new byte[65536];
    for (int n; (n = in.read(buf)) != -1; ) {
      check.run();
      out.write(buf, 0, n);
    }
    check.run();
  }

  static void zipEntry(ZipOutputStream zip, String filename, InputStream in, Check check)
      throws IOException {
    zip.putNextEntry(new ZipEntry(filename));
    copy(in, zip, check);
    zip.closeEntry();
  }
}
