package io.github.evillwb.gpthub.media;

/** The same plan drives the UI estimate, storage check and encoder settings. */
final class EditPlan {
  final long startUs, tailUs, estimate, lengthMs;
  final int width, height, fps, videoRate;
  final int rotation;
  final float speed;
  final boolean sound;
  final String suffix, mime;

  EditPlan(
      long duration,
      boolean audio,
      int w,
      int h,
      int sourceRate,
      String mode,
      long from,
      long to,
      boolean mute) {
    if (from < 0
        || to > duration
        || to <= from
        || to - from < 100
        || duration > Long.MAX_VALUE / 1000)
      throw new IllegalArgumentException("Choose at least 0.1 seconds within the file.");
    rotation = "right".equals(mode) ? 90 : "left".equals(mode) ? 270 : 0;
    speed = "slow".equals(mode) ? 0.5f : "fast".equals(mode) ? 2f : 1f;
    startUs = from * 1000;
    tailUs = (duration - to) * 1000;
    lengthMs = to - from;
    if ("normalize".equals(mode)) {
      if (!audio) throw new IllegalArgumentException("Choose a file with sound.");
      if (lengthMs > 3600000) throw new IllegalArgumentException("Select up to one hour of audio.");
      width = height = fps = videoRate = 0;
      sound = true;
      suffix = ".wav";
      mime = "audio/wav";
      estimate = lengthMs * 192 + 4096;
      return;
    }
    if ("gif".equals(mode) || "webp".equals(mode)) {
      if (w < 2 || h < 2) throw new IllegalArgumentException("Choose a video.");
      if (lengthMs > 15000)
        throw new IllegalArgumentException("Select up to 15 seconds for animation.");
      double factor = Math.min(1, 480.0 / Math.max(w, h));
      width = Math.max(2, (int) Math.round(w * factor));
      height = Math.max(2, (int) Math.round(h * factor));
      fps = 12;
      videoRate = 0;
      sound = false;
      suffix = "." + mode;
      mime = "image/" + mode;
      estimate = width * height * ((lengthMs * fps + 999) / 1000) * 2 + 1048576;
      return;
    }
    boolean audioOnly = "audio".equals(mode);
    if (audioOnly && !audio) throw new IllegalArgumentException("This file has no audio track.");
    if (!audioOnly && (w < 2 || h < 2)) throw new IllegalArgumentException("Choose a video file.");
    sound = audio && (audioOnly || !mute);
    suffix = audioOnly ? ".m4a" : ".mp4";
    mime = audioOnly ? "audio/mp4" : "video/mp4";
    int minor, major, rate;
    switch (mode) {
      case "audio":
        minor = major = rate = 0;
        break;
      case "small":
        minor = 480;
        major = 854;
        rate = 900000;
        break;
      case "balanced":
        minor = 720;
        major = 1280;
        rate = 2200000;
        break;
      case "high":
        minor = 1080;
        major = 1920;
        rate = 5000000;
        break;
      case "right":
      case "left":
      case "slow":
      case "fast":
      case "trim":
        minor = major = Math.max(w, h);
        rate = sourceRate > 0 ? Math.min(50000000, Math.max(1000000, sourceRate)) : 8000000;
        break;
      default:
        throw new IllegalArgumentException("Select an output type.");
    }
    double scale =
        audioOnly
            ? 0
            : Math.min(
                1, Math.min((double) minor / Math.min(w, h), (double) major / Math.max(w, h)));
    width = (int) Math.round(w * scale / 2) * 2;
    height = (int) Math.round(h * scale / 2) * 2;
    if (!audioOnly && (width < 2 || height < 2))
      throw new IllegalArgumentException("Unsupported video dimensions.");
    fps = "trim".equals(mode) ? 60 : 30;
    if (!audioOnly && !"trim".equals(mode) && sourceRate > 0)
      rate = Math.min(rate, Math.max(150000, (int) ((sourceRate - (audio ? 128000 : 0)) * 0.75)));
    videoRate = rate;
    estimate = Math.round((to - from) / 8000.0 / speed * (rate + (sound ? 128000 : 0)));
  }
}
