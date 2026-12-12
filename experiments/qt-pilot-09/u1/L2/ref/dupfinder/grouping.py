"""重複の判定、まとまりの統合、残すファイルの選択。"""

from .config import resolve
from .loader import load_recordings
from .titles import normalize_title

KINDS = ("title", "fingerprint")


def _title_match(a, b, ta, tb, tolerance):
    return (ta["base"] == tb["base"] and ta["episode"] == tb["episode"]
            and abs(a["duration_sec"] - b["duration_sec"]) <= tolerance)


def _fingerprint_match(a, b, threshold, min_segments):
    sa, sb = set(a["fingerprint"]), set(b["fingerprint"])
    if len(sa) < min_segments or len(sb) < min_segments:
        return False
    return len(sa & sb) / min(len(sa), len(sb)) >= threshold


def _rank(record, title, prefer):
    channel = prefer.index(record["channel"]) if record["channel"] in prefer else len(prefer)
    return (channel, -record["duration_sec"], -record["size_mb"], title["rerun"], record["recorded_at"],
            record["file_id"])


def find_duplicates(text, config=None):
    cfg = resolve(config)
    loaded = load_recordings(text)
    records = loaded["records"]
    titles = [normalize_title(r["title"]) for r in records]
    parent = list(range(len(records)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    edges = []
    for i in range(len(records)):
        for j in range(i + 1, len(records)):
            kinds = []
            if _title_match(records[i], records[j], titles[i], titles[j], cfg["tolerance_sec"]):
                kinds.append("title")
            if _fingerprint_match(records[i], records[j], cfg["fingerprint_threshold"], cfg["min_segments"]):
                kinds.append("fingerprint")
            for kind in kinds:
                edges.append((i, j, kind))
            if kinds:
                parent[find(i)] = find(j)
    components = {}
    for i in range(len(records)):
        components.setdefault(find(i), []).append(i)
    groups = []
    for members in components.values():
        if len(members) < 2:
            continue
        inside = set(members)
        reasons = [k for k in KINDS if any(kind == k and a in inside for a, _, kind in edges)]
        best = min(members, key=lambda i: _rank(records[i], titles[i], cfg["prefer_channels"]))
        keep = sorted({records[best]["file_id"]} | {records[i]["file_id"] for i in members if records[i]["protected"]})
        ids = sorted(records[i]["file_id"] for i in members)
        groups.append({"file_ids": ids, "reasons": reasons, "keep": keep,
                       "delete": [x for x in ids if x not in keep]})
    groups.sort(key=lambda g: g["file_ids"][0])
    groups = [{"group_id": f"G{n}", **g} for n, g in enumerate(groups, 1)]
    size = {r["file_id"]: r["size_mb"] for r in records}
    stats = {"records": len(records), "invalid": len(loaded["invalid"]), "groups": len(groups),
             "duplicate_files": sum(len(g["file_ids"]) - 1 for g in groups),
             "delete_files": sum(len(g["delete"]) for g in groups),
             "delete_mb": round(sum(size[x] for g in groups for x in g["delete"]), 1)}
    return {"groups": groups, "invalid": loaded["invalid"], "stats": stats}
