"""ans init：.git/info/exclude への追記だけ。.gitignore は変更しない。"""
import subprocess
from pathlib import Path


def find_git_dir(start):
    """(リポジトリのルート, info/exclude を置く git ディレクトリ) を返す。見つからなければ None。"""
    p = Path(start).resolve()
    for d in [p, *p.parents]:
        g = d / ".git"
        if g.is_dir():
            return d, g
        if g.is_file():  # worktree / submodule
            line = g.read_text(encoding="utf-8").strip()
            if line.startswith("gitdir:"):
                gd = (d / line[7:].strip()).resolve()
                cd = gd / "commondir"
                if cd.exists():
                    gd = (gd / cd.read_text(encoding="utf-8").strip()).resolve()
                return d, gd
    return None


def init_exclude(data_dir, repo_hint=None):
    """data_dir を除外する1行を .git/info/exclude に追記する。冪等。戻り値：(結果の行, 追跡中のファイル)。"""
    data_dir = Path(data_dir).resolve()
    found = find_git_dir(repo_hint or data_dir.parent)
    if not found:
        return ["Git リポジトリが見つかりません（除外設定は不要か、対象が Git 管理ではありません）。何も変更していません"], []
    root, gitdir = found
    try:
        rel = data_dir.relative_to(root).as_posix()
    except ValueError:
        return [f"データの場所がリポジトリの外です: {data_dir}。何も変更していません"], []
    pattern = f"/{rel}/"
    ex = gitdir / "info" / "exclude"
    existing = ex.read_text(encoding="utf-8") if ex.exists() else ""
    lines = [l.strip() for l in existing.splitlines()]
    out = []
    if pattern in lines or f"/{rel}" in lines:
        out.append(f"すでに除外済み: {pattern}（変更なし）")
    else:
        ex.parent.mkdir(parents=True, exist_ok=True)
        add = ("" if existing == "" or existing.endswith("\n") else "\n") + f"# AI夜勤のデータ（ans init）\n{pattern}\n"
        with open(ex, "a", encoding="utf-8", newline="\n") as f:
            f.write(add)
        out.append(f"除外を追記: {pattern}（{ex}）")
    tracked = []
    try:
        r = subprocess.run(["git", "-C", str(root), "ls-files", "--", rel], capture_output=True, text=True, timeout=20)
        if r.returncode == 0:
            tracked = [l for l in r.stdout.splitlines() if l]
    except (OSError, subprocess.SubprocessError):
        out.append("git を実行できないため、追跡状態は確認していません")
    if tracked:
        out.append(f"【要確認】すでに Git で追跡されているファイルがあります（{len(tracked)} 件）。除外設定では追跡は外れません。変更していません")
    return out, tracked
