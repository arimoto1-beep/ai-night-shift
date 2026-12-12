"""文章の要約。"""


def render_summary(result):
    stats = result["stats"]
    lines = [f"重複のまとまり: {stats['groups']}件",
             f"削除候補: {stats['delete_files']}件（{stats['delete_mb']:.1f} MB）",
             f"無効な行: {stats['invalid']}件"]
    for group in result["groups"]:
        delete = ", ".join(group["delete"]) if group["delete"] else "なし"
        lines.append(f"{group['group_id']}: 残す {', '.join(group['keep'])} / 削除 {delete}"
                     f"（理由: {', '.join(group['reasons'])}）")
    return "\n".join(lines) + "\n"
