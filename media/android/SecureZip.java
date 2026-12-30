package io.github.evillwb.gpthub.media;

import java.io.*;
import java.util.*;
import net.lingala.zip4j.ZipFile;
import net.lingala.zip4j.io.outputstream.ZipOutputStream;
import net.lingala.zip4j.model.*;
import net.lingala.zip4j.model.enums.*;

/** WinZip AES archives. Never pass archive paths directly to a filesystem. */
final class SecureZip implements Closeable {
  private static final long LIMIT = 512L * 1024 * 1024;
  private final ZipOutputStream zip;
  private long left = LIMIT;

  SecureZip(OutputStream out, char[] password) throws IOException {
    if (password.length < 8) throw new IOException("Password too short");
    zip = new ZipOutputStream(out, password);
  }

  void add(String name, InputStream in, DocumentFiles.Check check) throws IOException {
    ZipParameters p = new ZipParameters();
    p.setFileNameInZip(name);
    p.setEncryptFiles(true);
    p.setEncryptionMethod(EncryptionMethod.AES);
    p.setAesKeyStrength(AesKeyStrength.KEY_STRENGTH_256);
    zip.putNextEntry(p);
    left -= transfer(in, zip, left, check);
    zip.closeEntry();
  }

  public void close() throws IOException {
    zip.close();
  }

  private static long transfer(
      InputStream in, OutputStream out, long budget, DocumentFiles.Check check) throws IOException {
    long bytes = 0;
    byte[] buf = new byte[65536];
    for (int n; (n = in.read(buf)) != -1; ) {
      check.run();
      if ((bytes += n) > budget) throw new IOException("ZIP exceeds limit");
      if (out != null) out.write(buf, 0, n);
    }
    check.run();
    return bytes;
  }

  static void unpack(
      InputStream source,
      File cache,
      char[] password,
      DocumentFiles.Check check,
      DocumentFiles.EntryWriter writer)
      throws IOException {
    File file = File.createTempFile("hub-docs-", ".zip", cache);
    try {
      // Authenticate the entire frozen input before sending plaintext to a document provider.
      try (OutputStream out = new BufferedOutputStream(new FileOutputStream(file))) {
        transfer(source, out, LIMIT + 8 * 1024 * 1024, check);
      }
      try (ZipFile archive = new ZipFile(file, password)) {
        List<FileHeader> entries = archive.getFileHeaders();
        if (archive.isSplitArchive() || entries.size() > DocumentFiles.MAX_FILES)
          throw new IOException();
        Map<FileHeader, String> selected = new LinkedHashMap<>();
        Set<String> names = new HashSet<>();
        long left = LIMIT;
        for (FileHeader h : entries) {
          check.run();
          String path = h.getFileName().replace('\\', '/');
          if (path.startsWith("/")
              || path.contains(":")
              || Arrays.asList(path.split("/")).contains("..")
              || h.getUncompressedSize() < 0
              || h.getUncompressedSize() > left) throw new IOException();
          if (h.isDirectory()) {
            if (h.getUncompressedSize() != 0) throw new IOException();
            continue;
          }
          if (!h.isEncrypted() || h.getEncryptionMethod() != EncryptionMethod.AES)
            throw new IOException();
          try (InputStream in = archive.getInputStream(h)) {
            long size = transfer(in, null, left, check);
            if (size != h.getUncompressedSize()) throw new IOException();
            left -= size;
          }
          String name =
              DocumentFiles.unique(
                  path.substring(path.lastIndexOf('/') + 1), "", selected.size() + 1, names);
          if (selected.put(h, name) != null) throw new IOException();
        }
        if (selected.isEmpty()) throw new IOException();
        for (Map.Entry<FileHeader, String> entry : selected.entrySet()) {
          check.run();
          try (InputStream in = archive.getInputStream(entry.getKey())) {
            writer.write(entry.getValue(), in);
            if (in.read() != -1) throw new IOException();
          }
        }
      }
    } finally {
      file.delete();
    }
  }
}
