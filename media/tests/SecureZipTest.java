package io.github.evillwb.gpthub.media;

import java.io.*;
import java.util.*;

public class SecureZipTest {
  private static final String PASS = "Personal files 42!";

  static void unpack(byte[] zip, String key, boolean valid) throws Exception {
    List<String> names = new ArrayList<>();
    try {
      SecureZip.unpack(
          new ByteArrayInputStream(zip),
          new File("."),
          key.toCharArray(),
          () -> {},
          (name, in) -> {
            if (!valid) throw new AssertionError("Exposed unverified data");
            names.add(name);
            assert Arrays.equals(in.readAllBytes(), new byte[300000]);
          });
      assert valid && names.equals(Arrays.asList("example.txt", "Example (2).txt")) : names;
    } catch (IOException e) {
      if (valid) throw e;
    }
  }

  public static void main(String[] args) throws Exception {
    ByteArrayOutputStream out = new ByteArrayOutputStream();
    try (SecureZip zip = new SecureZip(out, PASS.toCharArray())) {
      for (String name : new String[] {"example.txt", "Example (2).txt"})
        zip.add(name, new ByteArrayInputStream(new byte[300000]), () -> {});
    }
    byte[] result = out.toByteArray();
    unpack(result, PASS, true);
    unpack(result, "wrong key", false);
    try (FileOutputStream file = new FileOutputStream("test.zip")) {
      file.write(result);
    }
    unpack(java.nio.file.Files.readAllBytes(new File("external.zip").toPath()), PASS, true);
    unpack(java.nio.file.Files.readAllBytes(new File("damaged.zip").toPath()), PASS, false);
    unpack(java.nio.file.Files.readAllBytes(new File("invalid.zip").toPath()), PASS, false);
    System.out.println(
        "AES ZIP round trips, password, integrity, path and collision checks passed.");
  }
}
