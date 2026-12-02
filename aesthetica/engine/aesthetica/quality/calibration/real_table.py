"""Markdown table of issue rates per group from real_eval JSONL files (python -m ...real_table v3a v3b)."""
import json
import sys
from collections import Counter, defaultdict

from .real_eval import EVAL

GROUPS = {"3DSK front (neutral)": lambda r: r["set"] == "3dsk",
          "London front neutral": lambda r: r["set"] == "london" and r["view"] == "neutral_front",
          "London front smiling": lambda r: r["set"] == "london" and r["view"] == "smiling_front",
          "London 3/4 neutral": lambda r: r["set"] == "london" and "3quarter" in r["view"] and r["view"].startswith("neutral"),
          "London 3/4 smiling": lambda r: r["set"] == "london" and "3quarter" in r["view"] and r["view"].startswith("smiling"),
          "London profile": lambda r: r["set"] == "london" and "profile" in r["view"]}


def key(i):
    if i["id"].startswith(("occlusion.self.", "occlusion.cropped.")):
        return ".".join(i["id"].split(".")[:2])
    if i["id"].startswith(("occlusion.hair.", "occlusion.object.")):
        reg = i["id"].split(".")[2]
        reg = {"temple_r": "temples", "temple_l": "temples", "brow_r": "brows", "brow_l": "brows", "eye_r": "eyes",
               "eye_l": "eyes", "cheek_r": "cheeks", "cheek_l": "cheeks"}.get(reg, reg)
        return ".".join(i["id"].split(".")[:2]) + "." + reg
    return i["id"] if i["type"] in ("resolution.low", "light.harsh_side") else i["type"]


def main(names):
    # later files override earlier ones for the same image (re-runs with newer code)
    by_file = {}
    for n in names:
        for l in (EVAL / f"{n}.jsonl").read_text().splitlines():
            if l.strip():
                r = json.loads(l)
                by_file[r["file"]] = r
    recs = list(by_file.values())
    cols = {}
    allkeys = Counter()
    for g, f in GROUPS.items():
        rs = [r for r in recs if f(r)]
        det = [r for r in rs if r.get("face_detected")]
        c, cm = Counter(), Counter()
        eyes = Counter()
        for r in det:
            ks = {key(i) for i in r.get("issues", [])}
            ksm = {key(i) for i in r.get("issues", []) if i["severity"] not in ("info", "minor")}
            c.update(ks)
            cm.update(ksm)
            for v in ((r.get("expression") or {}).get("eye_state") or {}).values():
                eyes[v["state"]] += 1
        cols[g] = (len(rs), len(det), c, cm, eyes, Counter(r.get("overall_label") for r in det))
        allkeys.update(c)
    hdr = "| issue type | " + " | ".join(f"{g} (n={v[0]}, faces={v[1]})" for g, v in cols.items()) + " |"
    print(hdr)
    print("|" + "---|" * (len(cols) + 1))
    for k, _ in allkeys.most_common():
        row = [k]
        for g, (n, nd, c, cm, eyes, labels) in cols.items():
            row.append(f"{100 * c[k] / max(nd, 1):.0f}% ({100 * cm[k] / max(nd, 1):.0f}%)" if c[k] else "0")
        print("| " + " | ".join(row) + " |")
    print()
    for g, (n, nd, c, cm, eyes, labels) in cols.items():
        print(f"* {g}: eye state per eye {dict(eyes)}; overall_label {dict(labels)}")


if __name__ == "__main__":
    main(sys.argv[1:])
