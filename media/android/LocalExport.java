package io.github.evillwb.gpthub.media;

import java.util.*;

/** Arguments for the offline, file-only FFmpeg editor. */
final class LocalExport {
  static List<String> command(String executable, String input, String output, EditPlan p) {
    List<String> args =
        new ArrayList<>(
            Arrays.asList(
                executable,
                "-nostdin",
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-progress",
                "pipe:1",
                "-nostats",
                "-filter_threads",
                "1",
                "-threads",
                "2",
                "-protocol_whitelist",
                "file",
                "-format_whitelist",
                "mov,matroska,webm,avi,wav,mp3,flac,ogg,aac,amr,mpegts,mpeg,flv",
                "-ss",
                Double.toString(p.startUs / 1000000.0),
                "-t",
                Double.toString(p.lengthMs / 1000.0),
                "-i",
                input,
                "-map_metadata",
                "-1",
                "-map_chapters",
                "-1",
                "-sn",
                "-dn"));
    if (p.suffix.equals(".wav")) {
      Collections.addAll(
          args,
          "-map",
          "0:a:0",
          "-vn",
          "-af",
          "loudnorm=I=-16:TP=-1.5:LRA=11",
          "-ar",
          "48000",
          "-ac",
          "2",
          "-c:a",
          "pcm_s16le");
    } else {
      String filter =
          "fps=" + p.fps + ",scale=" + p.width + ":" + p.height + ":flags=lanczos,setsar=1";
      Collections.addAll(args, "-map", "0:V:0", "-an");
      if (p.suffix.equals(".gif")) {
        filter +=
            ",split[a][b];[a]palettegen=stats_mode=single[p];[b][p]paletteuse=new=1:dither=bayer";
      } else if (p.suffix.equals(".webp")) {
        Collections.addAll(args, "-c:v", "libwebp_anim", "-quality", "80");
      } else throw new IllegalArgumentException();
      Collections.addAll(args, "-vf", filter, "-loop", "0");
    }
    args.add(output);
    return args;
  }
}
