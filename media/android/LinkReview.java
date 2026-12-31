package io.github.evillwb.gpthub.media;

import java.util.*;
import org.json.*;

/** Sequential page check. Only completed rows can become queue choices. */
final class LinkReview {
  private final int total;
  private final JSONArray rows = new JSONArray();
  private final Map<String, JSONObject> options = new HashMap<>();
  private boolean finished;
  private volatile String response = "";

  LinkReview(int total) {
    this.total = total;
  }

  String result() {
    return response;
  }

  synchronized Map<String, JSONObject> choices() {
    return finished ? new HashMap<>(options) : Collections.emptyMap();
  }

  synchronized void add(
      JSONObject row, String url, String key, JSONArray found, JSONObject matches,
      Set<String> existing) throws JSONException {
    if (finished) return;
    JSONArray safe = new JSONArray();
    Map<String, JSONObject> pending = new HashMap<>();
    for (int i = 0; i < found.length(); i++) {
      JSONObject opt = found.getJSONObject(i).put("source", url);
      if (matches != null && !matches.has(opt.getString("engine"))) continue;
      JSONObject visible = new JSONObject(opt.toString());
      if (opt.has("engine") && existing.contains(key + ":" + opt.getString("engine")))
        visible.put("duplicate", true);
      if (matches != null) {
        JSONObject match = matches.getJSONObject(opt.getString("engine"));
        visible.put("sourceQuality", match.getString("resolution"));
        visible.put("sourceBytes", match.getLong("bytes"));
      }
      visible.remove("source");
      visible.remove("link");
      String token = UUID.randomUUID().toString();
      pending.put(token, opt);
      safe.put(visible.put("token", token));
    }
    row.put("choices", safe);
    options.putAll(pending);
    append(row);
  }

  synchronized void error(JSONObject row, String reason) throws JSONException {
    if (!finished) append(row.put("error", reason));
  }

  private void append(JSONObject row) {
    rows.put(row);
    if (rows.length() == total) finish();
    else response = "{\"checked\":" + rows.length() + ",\"total\":" + total + "}";
  }

  synchronized boolean finish() {
    if (finished || rows.length() == 0) return false;
    finished = true;
    response = rows.toString();
    return true;
  }
}
