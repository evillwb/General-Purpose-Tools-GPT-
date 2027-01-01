package io.github.evillwb.gpthub.media;

public final class EditPlanTest {
  static void invalid(String mode, long from, long to) {
    try {
      new EditPlan(8000, false, 1280, 720, 2000000, mode, from, to, false);
      throw new AssertionError("Accepted " + mode + " " + from + ".." + to);
    } catch (IllegalArgumentException expected) {
    }
  }

  public static void main(String[] args) {
    EditPlan p = new EditPlan(8000, true, 2160, 3840, 16000000, "balanced", 250, 5250, false);
    EditPlan slow = new EditPlan(8000, true, 1280, 720, 2000000, "slow", 0, 8000, false);
    EditPlan fast = new EditPlan(8000, true, 1280, 720, 2000000, "fast", 0, 8000, false);
    assert slow.estimate == fast.estimate * 4 && fast.speed == 2f;
    assert new EditPlan(8000, true, 1280, 720, 2000000, "left", 0, 8000, false).rotation == 270;
    assert p.startUs == 250000 && p.tailUs == 2750000;
    assert p.width == 720 && p.height == 1280 && p.fps == 30;
    assert p.sound && p.estimate == 1455000;
    EditPlan s = new EditPlan(8000, true, 1280, 720, 1800000, "small", 0, 8000, true);
    assert s.width == 854 && s.height == 480 && !s.sound && s.videoRate == 900000;
    EditPlan trim = new EditPlan(8000, false, 1920, 1080, 9000000, "trim", 0, 8000, false);
    assert !trim.sound && trim.width == 1920 && trim.videoRate == 9000000;
    EditPlan low = new EditPlan(8000, true, 640, 480, 1000000, "high", 0, 8000, false);
    assert low.width == 640 && low.height == 480 && low.videoRate < 1000000;
    EditPlan a = new EditPlan(8000, true, 0, 0, 0, "audio", 0, 8000, true);
    assert a.sound && a.width == 0 && a.estimate == 128000 && a.suffix.equals(".m4a");
    invalid("audio", 0, 8000);
    invalid("balanced", 0, 8001);
    invalid("trim", -10, 5000);
    invalid("small", 4900, 4901);
    invalid("trim", 4000, 1000);
    invalid("unknown", 0, 8000);
    System.out.println("Editor sizing, bitrate, sound, limits, estimates and trim offsets passed.");
  }
}
