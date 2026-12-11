"""List Firefox's offline translation models (Mozilla, MPL-2.0) and pick the newest
released version of every language pair. Writes models.json for Vanish."""
import json, sys, urllib.request

BASE = "https://firefox.settings.services.mozilla.com/v1/buckets/main/collections"
CDN = "https://firefox-settings-attachments.cdn.mozilla.net/"


def get(url):
    with urllib.request.urlopen(url, timeout=60) as r:
        return json.load(r)


def vkey(v):
    # "1.0", "2.1a3": released versions sort above alpha/beta of the same number
    import re
    m = re.match(r"(\d+)\.(\d+)(?:([ab])(\d+))?", v or "0.0")
    if not m:
        return (0, 0, 0, 0)
    tag = {"a": 0, "b": 1, None: 2}[m.group(3)]
    return (int(m.group(1)), int(m.group(2)), tag, int(m.group(4) or 0))


def main(out):
    recs = None
    for coll in ("translations-models-v2", "translations-models"):
        try:
            recs = get(f"{BASE}/{coll}/records")["data"]
            print("collection", coll, len(recs), "records")
            break
        except Exception as e:  # noqa
            print("collection", coll, "failed:", e)
    if not recs:
        sys.exit("no model records")
    print("example record:", json.dumps(recs[0])[:1500])
    print("record keys:", sorted({k for r in recs for k in r}))
    print("filters:", sorted({str(r.get("filter_expression")) for r in recs})[:20])
    print("archs:", sorted({str(r.get("architecture")) for r in recs}))
    pairs = {}
    for r in recs:
        flt = r.get("filter_expression") or ""
        if flt not in ("", "env.appinfo.OS == 'Android'"):
            continue  # nightly-only, or desktop-only
        android = flt != ""
        a = r.get("attachment") or {}
        key = (r.get("sourceLanguage") or r["fromLang"], r.get("targetLanguage") or r["toLang"])
        p = pairs.setdefault(key, {})
        p.setdefault((android, r["version"]), []).append({
            "type": r["fileType"], "name": r["name"], "size": a.get("size"), "file": a.get("filename"),
            "sha256": a.get("hash"), "url": CDN + a.get("location", ""),
            "arch": r.get("architecture"),
        })
    result = []
    for (f, t), versions in sorted(pairs.items()):
        # Phones: use Firefox for Android's own models when there are any.
        has_android = any(a for a, _ in versions)
        v = max((k for k in versions if k[0] == has_android), key=lambda k: vkey(k[1]))
        files = {x["type"]: x for x in versions[v]}
        v = v[1] + (" (android)" if has_android else "")
        if "model" not in files:
            continue
        result.append({"from": f, "to": t, "version": v,
                       "bytes": sum(x["size"] or 0 for x in files.values()),
                       "files": files})
    json.dump({"pairs": result}, open(out, "w"), indent=1)
    langs = sorted({p["from"] for p in result} | {p["to"] for p in result})
    print(len(result), "pairs;", len(langs), "languages:", " ".join(langs))
    for p in result[:200]:
        print(f'{p["from"]}->{p["to"]} v{p["version"]} {p["bytes"]/1e6:.1f} MB', sorted(p["files"]), p["files"]["model"]["name"], p["files"]["model"].get("arch"))


if __name__ == "__main__":
    main(sys.argv[1])
