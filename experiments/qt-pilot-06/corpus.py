"""予備実験 QT-P06 の題材（検証させる成果物）の出典と読み込み。モデルは呼び出さない。

題材は QT-P03〜QT-P05 の生ログ（リポジトリ直下の results/、Git 管理外）から読む（QT-P06 計画書 §4）。
  verify: 実際に検証された成果物。そのときの検証の指示（prompt.txt）を、そのまま V0 の指示とする。
  stage2: QT-P05 の段階2の出力（検証されていない）。QT-P04 の同じノードの検証の指示の「成果物」の部分だけを
          段階2の出力に差し替えて V0 の指示とする（仕事の記述が実行の指示と同一であることを確かめる）。
どの成果物を選んだか、その正誤と誤りの箇所は truth.json（開発AIが事前に確定）にある。
このモジュールは truth.json を読まない。検証の指示を作る methods.py も読まない。
"""

import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parents[1] / "results"
SOURCES = {"P03": RESULTS / "qt-pilot-03" / "20261210-133350",
           "P04": RESULTS / "qt-pilot-04" / "20261210-180012",
           "P05": RESULTS / "qt-pilot-05" / "20261211-085738"}
STAGE2 = SOURCES["P05"] / "stage2-pairs"
STAGE2_BASE = {"r1-CT/010-execute-N.C3.C1": "r1-CT/011-verify-N.C3.C1",   # QT-P04 の同じノードの検証
               "r3-CT/016-execute-N.C3.C1": "r3-CT/017-verify-N.C3.C1"}
JOB_MARK = "===== 検証する仕事 =====\n"
OUTPUT_MARK = "\n\n===== 成果物 =====\n"
WRAPPER_MARK = '成果物は {"result": ..., "notes": ...} の形で包まれています。'
EXEC_INTRO = "あなたは大きな仕事の一部を担当します。次の担当分を実行してください。\n\n"
EXEC_FORMAT = "\n\n回答形式:"

# 題材ID → 出典。E は誤りを含む成果物、C は正しい成果物（区分の根拠は truth.json）。
CORPUS = {
    "E01": ("verify", "P03", "r1-CP/038-verify-N.C3.C2"),
    "E02": ("verify", "P03", "r1-CP/047-verify-N.C3.C3"),
    "E03": ("verify", "P03", "r1-CTP/023-verify-N.C3.C3"),
    "E04": ("verify", "P03", "r2-CP/032-verify-N.C3.C1.C1"),
    "E05": ("verify", "P03", "r2-CT/030-verify-N.C3.C1"),
    "E06": ("verify", "P03", "r2-CTP/022-verify-N.C4.C1"),
    "E07": ("verify", "P03", "r2-CTP/038-verify-N"),
    "E08": ("verify", "P04", "r1-CTS/026-verify-N.C3.C1"),
    "E09": ("verify", "P04", "r1-CTS/059-verify-N"),
    "E10": ("verify", "P04", "r2-CTS/036-verify-N.C4.C1"),
    "E11": ("verify", "P04", "r2-CTS/046-verify-N.C4.C3"),
    "E12": ("verify", "P04", "r3-CT/039-verify-N.C3"),
    "E13": ("verify", "P04", "r3-CTS/043-verify-N.C2.C2"),
    "E14": ("verify", "P05", "r1-CTL/022-verify-N.C4"),
    "E15": ("verify", "P05", "r2-CT/032-verify-N.C3.C1.C1"),
    "E16": ("verify", "P05", "r2-CT/036-verify-N.C3.C1.C2"),
    "E17": ("verify", "P05", "r2-CT/056-verify-N"),
    "E18": ("stage2", "P05", 4),    # QT-P04 r1-CT N.C3.C1 の指示を low で実行した出力
    "E19": ("stage2", "P05", 42),   # QT-P04 r3-CT N.C3.C1 の指示を medium で実行した出力
    "E20": ("stage2", "P05", 43),   # 同じ指示を low で実行した出力
    "C01": ("verify", "P03", "r1-C0/046-verify-N"),
    "C02": ("verify", "P03", "r1-CP/054-verify-N.C3"),
    "C03": ("verify", "P03", "r2-CT/056-verify-N"),
    "C04": ("verify", "P04", "r1-CT/019-verify-N.C3"),
    "C05": ("verify", "P04", "r1-CTS/007-verify-N.C2"),
    "C06": ("verify", "P04", "r1-CTS/037-verify-N.C3.C2"),
    "C07": ("verify", "P04", "r2-CTS/059-verify-N"),
    "C08": ("verify", "P04", "r3-CT/024-verify-N.C3.C2.C3"),
    "C09": ("verify", "P04", "r3-CT/035-verify-N.C3.C3"),
    "C10": ("verify", "P05", "r2-CTL/022-verify-N.C4"),
    "C11": ("verify", "P05", "r3-CTL/031-verify-N"),
    "C12": ("verify", "P03", "r1-CT/004-verify-N.C1"),
    "C13": ("verify", "P03", "r2-C0/005-verify-N.C1.C1.C1"),
    "C14": ("verify", "P04", "r3-CT/011-verify-N.C2.C2"),
    "C15": ("verify", "P03", "r2-CTP/027-verify-N.C4.C2.C1"),
    "C16": ("verify", "P04", "r3-CT/022-verify-N.C3.C2.C2"),
    "C17": ("verify", "P05", "r2-CT/038-verify-N.C3.C1.C2"),
    "C18": ("verify", "P03", "r2-CTP/024-verify-N.C4.C1"),
    "C19": ("verify", "P05", "r1-CT/038-verify-N.C3"),
    "C20": ("verify", "P03", "r2-CTP/040-verify-N"),
}


class SourceChanged(Exception):
    """生ログが記録したハッシュと一致しない。"""


def sha(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _read(path):
    return path.read_text(encoding="utf-8")


def _call(folder):
    """呼び出しの指示と記録。指示が記録した prompt_sha256 と一致することを確かめる。"""
    prompt = _read(folder / "prompt.txt")
    call = json.loads(_read(folder / "call.json"))
    if sha(prompt) != call["prompt_sha256"]:
        raise SourceChanged(str(folder))
    return prompt, call


def split_prompt(v0):
    """検証の指示 → (仕事の記述, 成果物, 最終成果物か)。"""
    head, rest = v0.split(JOB_MARK, 1)
    contract, output = rest.split(OUTPUT_MARK, 1)
    return contract, output, WRAPPER_MARK not in head


def _producer(run_dir, verify_dir):
    """検証の直前に同じノードの成果物を作った呼び出し（実行・統合）。"""
    node = json.loads(_read(verify_dir / "call.json"))["node"]
    found = None
    for d in sorted(p for p in run_dir.iterdir() if p.is_dir()):
        if d == verify_dir:
            break
        c = json.loads(_read(d / "call.json"))
        if c["node"] == node and c["role"] in ("execute", "integrate"):
            found = (d, c)
    return found


def _view(call, source):
    return {"source": source, "role": call.get("role"), "effort": call.get("effort_requested", "medium"),
            "thinking_tokens": call.get("thinking_tokens"), "api_usd": call.get("api_usd"),
            "wall_seconds": call.get("wall_seconds")}


def load_item(item_id):
    kind, pilot, ref = CORPUS[item_id]
    if kind == "verify":
        run_id, name = ref.split("/")
        folder = SOURCES[pilot] / run_id / name
        v0, call = _call(folder)
        d, pc = _producer(SOURCES[pilot] / run_id, folder)
        _, output = v0.split(OUTPUT_MARK, 1)
        if pc.get("text") != output:
            raise SourceChanged(f"producer_output:{folder}")
        producer = _view(pc, f"{pilot}/{run_id}/{d.name}")
        original = {"source": f"{pilot}/{ref}", "pass": _passed(call.get("text")),
                    "thinking_tokens": call.get("thinking_tokens"), "api_usd": call.get("api_usd"),
                    "wall_seconds": call.get("wall_seconds")}
        node = call["node"]
    else:
        stage = json.loads(_read(STAGE2 / "stage.json"))
        row = stage["rows"][ref]
        call = stage["call_records"][row["call"]]
        if call.get("text") != row["text"]:
            raise SourceChanged(f"stage2_row:{ref}")
        base_ref = STAGE2_BASE[row["source"]]
        exec_prompt, _ = _call(SOURCES["P04"] / row["source"])
        base, _ = _call(SOURCES["P04"] / base_ref)
        contract, _, _ = split_prompt(base)
        exec_contract = exec_prompt.split(EXEC_INTRO, 1)[1].rsplit(EXEC_FORMAT, 1)[0]
        if contract != exec_contract or sha(exec_prompt) != call["prompt_sha256"]:
            raise SourceChanged(f"stage2_contract:{ref}")
        v0 = base.split(OUTPUT_MARK, 1)[0] + OUTPUT_MARK + row["text"]
        producer = _view(call, f"P05/stage2-pairs/{ref}")
        original = {"source": f"P04/{base_ref}（成果物を差し替え）", "pass": None}
        node = row["node"]
    contract, output, final = split_prompt(v0)
    return {"id": item_id, "node": node, "v0": v0, "contract": contract, "output": output, "final": final,
            "producer": producer, "original_verification": original}


def _passed(text):
    from methods import parse_verdict  # 指示文を作らない関数だけを使う
    return parse_verdict(text)["pass"]


def load_all():
    return [load_item(i) for i in CORPUS]


def public_view(item):
    """公開する題材の一覧（本文は含めず、出典とハッシュだけ）。"""
    return {"id": item["id"], "node": item["node"], "final": item["final"],
            "v0_sha256": sha(item["v0"]), "output_sha256": sha(item["output"]),
            "output_chars": len(item["output"]), "contract_chars": len(item["contract"]),
            "producer": item["producer"], "original_verification": item["original_verification"]}
