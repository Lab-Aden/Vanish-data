"""Bundle Firefox Translations models into one Vanish language pack per language:
<lang>.vtrans = tar of en-<lang>/ and <lang>-en/ folders (decompressed files + pack.json).
Usage: packs.py models.json outdir"""
import io, json, os, subprocess, sys, tarfile, urllib.request

models, out = sys.argv[1], sys.argv[2]
os.makedirs(out, exist_ok=True)
pairs = json.load(open(models))["pairs"]
by_lang = {}
for p in pairs:
    if "en" not in (p["from"], p["to"]):
        continue
    other = p["to"] if p["from"] == "en" else p["from"]
    by_lang.setdefault(other, []).append(p)


def fetch(url):
    for attempt in range(5):
        try:
            raw = urllib.request.urlopen(url, timeout=300).read()
            break
        except Exception as e:  # noqa
            print("retry", url, e)
    else:
        raise SystemExit("download failed: " + url)
    if raw[:4] == b"\x28\xb5\x2f\xfd":
        raw = subprocess.run(["zstd", "-dc"], input=raw, capture_output=True, check=True).stdout
    elif raw[:2] == b"\x1f\x8b":
        import gzip
        raw = gzip.decompress(raw)
    return raw


index = []
for lang, ps in sorted(by_lang.items()):
    path = os.path.join(out, f"{lang}.vtrans")
    with tarfile.open(path, "w", format=tarfile.USTAR_FORMAT) as tar:
        dirs = []
        for p in ps:
            d = f'{p["from"]}-{p["to"]}'
            info = {"from": p["from"], "to": p["to"], "version": p["version"], "files": {}}
            for typ, x in p["files"].items():
                data = fetch(x["url"])
                ti = tarfile.TarInfo(f"{d}/{x['name']}")
                ti.size = len(data)
                tar.addfile(ti, io.BytesIO(data))
                info["files"][typ] = x["name"]
                info["arch"] = x.get("arch")
            j = json.dumps(info).encode()
            ti = tarfile.TarInfo(f"{d}/pack.json")
            ti.size = len(j)
            tar.addfile(ti, io.BytesIO(j))
            dirs.append(d)
    size = os.path.getsize(path)
    index.append({"lang": lang, "pairs": dirs, "bytes": size})
    print(lang, dirs, f"{size/1e6:.1f} MB", flush=True)
json.dump(index, open(os.path.join(out, "translate.json"), "w"), indent=1)
