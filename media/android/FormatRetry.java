package io.github.evillwb.gpthub.media;

import java.util.*;
import org.json.*;

/** A single review of an existing video task. Only its public preset labels reach the UI. */
final class FormatRetry {
  final String id, link;
  private final String previous, key;
  private final Map<String, JSONObject> choices = new HashMap<>();
  volatile String result = "";

  static boolean eligible(JSONObject job) {
    return job.optString("state").matches("failed|paused")
        && job.has("engine") && job.has("link") && job.has("linkKey")
        && !job.has("completeBytes") && !job.has("outputBytes")
        && job.optString("mode").equals("original");
  }

  FormatRetry(JSONObject job) throws JSONException {
    id = job.getString("id");
    link = job.getString("link");
    previous = job.getString("engine");
    key = job.getString("linkKey");
  }

  private boolean duplicate(String engine, List<JSONObject> jobs) {
    for (JSONObject job : jobs)
      if (!id.equals(job.optString("id")) && key.equals(job.optString("linkKey"))
          && engine.equals(job.optString("engine")) && "original".equals(job.optString("mode")))
        return true;
    return false;
  }

  void prepare(JSONObject info, JSONArray presets, List<JSONObject> jobs) throws JSONException {
    JSONObject matches = info.getJSONObject("matches");
    JSONArray visible = new JSONArray();
    for (int i = 0; i < presets.length(); i++) {
      JSONObject opt = presets.getJSONObject(i);
      String engine = opt.getString("engine");
      if (engine.equals(previous) || !matches.has(engine)) continue;
      JSONObject match = matches.getJSONObject(engine);
      boolean used = duplicate(engine, jobs);
      if (!used) choices.put(engine, opt);
      visible.put(new JSONObject()
          .put("engine", engine)
          .put("quality", opt.getString("quality"))
          .put("sourceQuality", match.getString("resolution"))
          .put("sourceBytes", match.getLong("bytes"))
          .put("duplicate", used));
    }
    result = new JSONObject().put("title", info.getString("title")).put("choices", visible).toString();
  }

  JSONObject replacement(JSONObject job, String engine, List<JSONObject> jobs) throws Exception {
    if (result.isEmpty() || !eligible(job) || !id.equals(job.getString("id"))
        || !link.equals(job.getString("link")) || !key.equals(job.getString("linkKey"))
        || !previous.equals(job.getString("engine")))
      throw new Exception("This task changed. Check its formats again.");
    JSONObject opt = choices.get(engine);
    if (opt == null) throw new Exception("Choose an available format.");
    if (duplicate(engine, jobs)) throw new Exception("This format is already in Downloads.");
    // Preserve the original destination grant, playlist, identity and queue position.
    JSONObject next = new JSONObject(job.toString());
    for (String field : new String[] {"name", "type", "quality", "engine", "size"})
      next.put(field, opt.get(field));
    next.remove("resolution");
    return next.put("inputName", opt.getString("name"))
        .put("bytes", 0).put("speed", 0).put("saving", false).put("transferring", false)
        .put("state", "queued").put("message", "");
  }
}
