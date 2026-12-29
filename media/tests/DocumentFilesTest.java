package io.github.evillwb.gpthub.media;

import java.io.*;
import java.util.*;
import java.util.zip.*;

public class DocumentFilesTest {
  public static void main(String[] args) throws Exception {
    if (args.length == 1) {
      List<String> entries = new ArrayList<>();
      try (InputStream file = new FileInputStream(args[0])) {
        DocumentFiles.unpack(
            file,
            () -> {},
            (name, input) -> {
              entries.add(name);
              assert input.readAllBytes().length > 0;
            });
      }
      assert entries.size() == 3 && entries.get(0).equals("Playlist.m3u8");
      System.out.println("Library ZIP opened by Android file manager");
    }
    Set<String> names = new HashSet<>();
    assert DocumentFiles.unique("test.txt", "", 1, names).equals("test.txt");
    assert DocumentFiles.unique("TEST.txt", "", 2, names).equals("TEST (2).txt");
    assert DocumentFiles.unique("pic.jpg", "Trip", 1, names).equals("Trip-001.jpg");
    assert !DocumentFiles.name("../../escape").contains("/");
    assert !DocumentFiles.name("a\\b").contains("\\");
    assert DocumentFiles.name("..").equals("File");
    byte[] body = new byte[200000];
    new Random(100).nextBytes(body);
    ByteArrayOutputStream bytes = new ByteArrayOutputStream();
    try (ZipOutputStream zip = new ZipOutputStream(bytes)) {
      for (String name : names)
        DocumentFiles.zipEntry(zip, name, new ByteArrayInputStream(body), () -> {});
    }
    try (ZipInputStream zip = new ZipInputStream(new ByteArrayInputStream(bytes.toByteArray()))) {
      for (ZipEntry e; (e = zip.getNextEntry()) != null; ) {
        assert names.remove(e.getName());
        assert Arrays.equals(body, zip.readAllBytes());
      }
      assert names.isEmpty();
    }
    DocumentFiles.unpack(
        new ByteArrayInputStream(bytes.toByteArray()),
        () -> {},
        (filename, in) -> {
          names.add(filename);
          assert Arrays.equals(body, in.readAllBytes());
        });
    assert names.size() == 3;
    bytes.reset();
    try (ZipOutputStream zip = new ZipOutputStream(bytes)) {
      DocumentFiles.zipEntry(zip, "../escape", new ByteArrayInputStream(body), () -> {});
    }
    try {
      DocumentFiles.unpack(
          new ByteArrayInputStream(bytes.toByteArray()),
          () -> {},
          (filename, in) -> {
            throw new AssertionError("Unsafe path");
          });
      throw new AssertionError("Accepted path");
    } catch (IOException expected) {
    }
    bytes.reset();
    try {
      DocumentFiles.copy(
          new ByteArrayInputStream(body),
          bytes,
          () -> {
            if (bytes.size() > 0) throw new InterruptedIOException();
          });
      throw new AssertionError();
    } catch (InterruptedIOException expected) {
      assert bytes.size() == 65536;
    }
    System.out.println(
        "ZIP round trip, safe names, collision handling, numbering and cancellation passed.");
  }
}
