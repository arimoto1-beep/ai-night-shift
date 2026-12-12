"""番組名・話数・長さによる重複の判定とまとまり。"""

from .loader import load_recordings
from .titles import normalize_title

DEFAULT_TOLERANCE = 120


def find_duplicates(text, config=None):
    tolerance = (config or {}).get("tolerance_sec", DEFAULT_TOLERANCE)
    loaded = load_recordings(text)
    records = loaded["records"]
    titles = [normalize_title(r["title"]) for r in records]
    parent = list(range(len(records)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(len(records)):
        for j in range(i + 1, len(records)):
            if (titles[i]["base"] == titles[j]["base"] and titles[i]["episode"] == titles[j]["episode"]
                    and abs(records[i]["duration_sec"] - records[j]["duration_sec"]) <= tolerance):
                parent[find(i)] = find(j)
    components = {}
    for i in range(len(records)):
        components.setdefault(find(i), []).append(i)
    groups = sorted((sorted(records[i]["file_id"] for i in members)
                     for members in components.values() if len(members) >= 2), key=lambda ids: ids[0])
    groups = [{"group_id": f"G{n}", "file_ids": ids} for n, ids in enumerate(groups, 1)]
    stats = {"records": len(records), "invalid": len(loaded["invalid"]), "groups": len(groups),
             "duplicate_files": sum(len(g["file_ids"]) - 1 for g in groups)}
    return {"groups": groups, "invalid": loaded["invalid"], "stats": stats}
