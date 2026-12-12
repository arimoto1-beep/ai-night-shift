"""請求書の文章。"""


def render_invoice(result):
    """bill の結果から請求書の文章を作る。"""
    stats = result["stats"]
    out = [f"請求書: {stats['records']}件 / 合計 {stats['total']}円"]
    for entry in result["customers"]:
        text = f"{entry['account']}: {entry['count']}件 {entry['total']}円"
        if entry["adjustment"] > 0:
            text += f"（最低料金の調整 {entry['adjustment']}円を含む）"
        out.append(text)
    if stats["volume_lines"] > 0:
        out.append(f"数量割引の対象: {stats['volume_lines']}件")
    out.append(f"無効な行: {stats['invalid']}件")
    return "\n".join(out) + "\n"
