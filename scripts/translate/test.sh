#!/usr/bin/env bash
# Usage: test.sh <models.json> <from> <to> <translator-cli> "<text>"
set -euo pipefail
M=$1; F=$2; T=$3; CLI=$4; TEXT=$5
D=$(mktemp -d)
python3 -I - "$M" "$F" "$T" "$D" <<'PY'
import json, sys, urllib.request, gzip, os
m, f, t, d = sys.argv[1:]
p = next(p for p in json.load(open(m))["pairs"] if p["from"] == f and p["to"] == t)
paths = {}
for typ, x in p["files"].items():
    raw = urllib.request.urlopen(x["url"], timeout=300).read()
    if raw[:2] == b"\x1f\x8b":
        raw = gzip.decompress(raw)
    elif raw[:4] == b"\x28\xb5\x2f\xfd":
        import subprocess
        raw = subprocess.run(["zstd", "-dc"], input=raw, capture_output=True, check=True).stdout
    name = x["name"]
    open(os.path.join(d, name), "wb").write(raw)
    paths[typ] = os.path.join(d, name)
    print(typ, name, len(raw))
vocabs = [paths["vocab"]] * 2 if "vocab" in paths else [paths["srcvocab"], paths["trgvocab"]]
prec = "int8shiftAlphaAll" if "alphas" in paths["model"] else "int8shiftAll"
cfg = {
  "models": [paths["model"]], "vocabs": vocabs, "beam-size": 1, "normalize": 1.0, "word-penalty": 0,
  "max-length-break": 128, "mini-batch-words": 1024, "workspace": 128, "max-length-factor": 2.0,
  "skip-cost": True, "cpu-threads": 0, "quiet": True, "quiet-translation": True, "gemm-precision": prec,
  "alignment": "soft",
}
if "lex" in paths:
    cfg["shortlist"] = [paths["lex"], False]
import json as j
open(os.path.join(d, "config.yml"), "w").write(j.dumps(cfg))  # JSON is valid YAML
print(open(os.path.join(d, "config.yml")).read())
PY
echo "$TEXT" | /usr/bin/time -v "$CLI" --model-config-paths "$D/config.yml" 2> "$D/time.txt" | tee "$D/out.txt"
echo; grep -E "Elapsed|Maximum resident" "$D/time.txt"
test -s "$D/out.txt"
