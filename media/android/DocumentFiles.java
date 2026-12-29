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

  interface EntryWriter {
    void write(String name, InputStream input) throws IOException;
  }

  static void unpack(InputStream input, Check check, EntryWriter writer) throws IOException {
    Set<String> names = new HashSet<>();
    try (ZipInputStream zip = new ZipInputStream(new BufferedInputStream(input))) {
      long[] left = {512L * 1024 * 1024};
      InputStream bounded =
          new FilterInputStream(zip) {
            @Override
            public int read(byte[] buf, int off, int len) throws IOException {
              int n = super.read(buf, off, len);
              if (n > 0 && (left[0] -= n) < 0) throw new IOException("ZIP exceeds limit");
              return n;
            }

            @Override
            public int read() throws IOException {
              int value = super.read();
              if (value != -1 && --left[0] < 0) throw new IOException("ZIP exceeds limit");
              return value;
            }
          };
      int count = 0;
      for (ZipEntry entry; (entry = zip.getNextEntry()) != null; ) {
        check.run();
        String path = entry.getName().replace('\\', '/');
        if (++count > MAX_FILES
            || path.startsWith("/")
            || path.contains(":")
            || Arrays.asList(path.split("/")).contains("..")
            || entry.getSize() > left[0]) throw new IOException("Unsafe archive");
        if (entry.isDirectory()) {
          if (bounded.read() != -1) throw new IOException("Unexpected folder data");
          continue;
        }
        String flat = unique(path.substring(path.lastIndexOf('/') + 1), "", count, names);
        writer.write(flat, bounded);
        if (bounded.read() != -1) throw new IOException("Incomplete copy");
      }
      if (names.isEmpty()) throw new IOException("No files");
    }
  }
}
