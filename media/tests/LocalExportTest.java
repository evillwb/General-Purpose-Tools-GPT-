package io.github.evillwb.gpthub.media;

public class LocalExportTest {
  public static void main(String[] args) throws Exception {
    for (String mode : new String[] {"gif", "webp", "normalize"}) {
      EditPlan p = new EditPlan(4000, true, 640, 360, 0, mode, 500, 2500, false);
      assert p.estimate > 0;
      assert mode.equals("normalize")
          ? p.sound && p.suffix.equals(".wav")
          : (!p.sound && p.width == 480 && p.height == 270);
      Process process =
          new ProcessBuilder(LocalExport.command("ffmpeg", "sample.mp4", "output" + p.suffix, p))
              .redirectError(ProcessBuilder.Redirect.INHERIT)
              .redirectOutput(ProcessBuilder.Redirect.DISCARD)
              .start();
      if (process.waitFor() != 0) throw new AssertionError(mode);
    }
    try {
      new EditPlan(18000, true, 640, 360, 0, "gif", 0, 16000, false);
      throw new AssertionError("Accepted long GIF");
    } catch (IllegalArgumentException expected) {
    }
    EditPlan portrait = new EditPlan(15000, false, 1080, 1920, 0, "webp", 0, 15000, false);
    assert portrait.width == 270 && portrait.height == 480;
    EditPlan hour = new EditPlan(3600000, true, 0, 0, 0, "normalize", 0, 3600000, false);
    assert hour.estimate > 691200000;
    try {
      new EditPlan(3600001, true, 0, 0, 0, "normalize", 0, 3600001, false);
      throw new AssertionError("Accepted over an hour");
    } catch (IllegalArgumentException expected) {
    }
    EditPlanTest.invalid("normalize", 0, 8000);
  }
}
