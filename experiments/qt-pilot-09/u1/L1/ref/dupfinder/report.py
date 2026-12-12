"""結果の一覧の文章。"""


def render_list(result):
    lines = [f"重複のまとまり: {result['stats']['groups']}件"]
    lines += [f"{g['group_id']}: {', '.join(g['file_ids'])}" for g in result["groups"]]
    return "\n".join(lines) + "\n"
