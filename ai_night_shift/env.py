"""実行環境アダプタ（S4：接続口と Fake だけ。実環境は未構築・未承認）。
`capabilities()` は、環境が実機で確認された能力（"verified"）だけを返す。AI が判断した「必要な能力（needs）」とは別のもの。
確認されていない能力を要する仕事は、実行せずに保留にする（別の環境・弱い方式への自動切り替えはしない）。"""


class FakeEnv:
    """試験用。決まった能力を持ち、execute は決まった応答（JSON 文字列または dict）を返す。"""
    name = "fake-env"

    def __init__(self, caps=None, responses=()):
        self._caps = dict(caps or {})
        self.responses = list(responses)
        self.calls = []

    def capabilities(self):
        return dict(self._caps)

    def execute(self, item, ctx):
        self.calls.append(item["id"])
        return self.responses.pop(0)


# ---- 作業領域・コード実行（E-1。接続口と Fake だけ。実環境は未構築・未承認） ----
# 必要な能力（すべて verified が条件。1つでも欠ければ保留。自動切替なし）。
# 実行環境の通信は既定で遮断（network_restriction）。AI サービスへの通信は AI アダプタの側で、生成コードの通信とは別。
NEED_CAPS = {
    "workspace_files": ["workspace_isolation"],
    "code_exec": ["workspace_isolation", "code_execution_isolation", "credential_separation", "resource_limits",
                  "evidence_export", "forced_stop", "network_restriction"],
}


class Workspace:
    def __init__(self, path, baseline, skipped=()):
        self.path, self.baseline, self.skipped = path, baseline, list(skipped)


class FakeWorkspaceEnv:
    """試験用。作業領域は本物のフォルダ（管理領域の外）で、複製・除外・差分は実際に動く。
    run は何も実行せず、決められた結果を返す（隔離・通信の遮断は、この Fake では試験できない＝実機の確認の対象）。"""
    name = "fake-workspace-env"

    def __init__(self, base, caps=None, run_results=(), source=None):
        self.base = str(base)
        self._caps = dict(caps if caps is not None else {c: "verified" for cs in NEED_CAPS.values() for c in cs})
        self.run_results = list(run_results)
        self.source = source
        self.calls, self.runs, self.stopped = [], [], []

    def capabilities(self):
        return dict(self._caps)

    def required_caps(self, need):
        return NEED_CAPS.get(need, [need])

    def prepare_workspace(self, item, files=None):
        """item の作業領域を新しく用意する。files（{パス: 内容}）があればそれを、なければ source の複製（除外つき）を置く。"""
        import os
        import shutil

        from . import workspace as W
        path = os.path.join(self.base, item["id"])
        if os.path.isdir(path):
            shutil.rmtree(path)
        skipped = []
        if files is not None:
            W.apply_changes_new(path, files)
        elif self.source:
            skipped = W.copy_source(self.source, path)
        else:
            os.makedirs(path)
        self.calls.append(item["id"])
        return Workspace(path, W.manifest(path), skipped)

    def run(self, ws, command, limits):
        self.runs.append((command, dict(limits)))
        r = self.run_results.pop(0) if self.run_results else {"exit": 0, "stdout": "", "seconds": 0.0, "timed_out": False}
        return dict(r)

    def stop(self, ws):
        self.stopped.append(ws.path)

    def teardown(self, ws):
        import shutil
        shutil.rmtree(ws.path, ignore_errors=True)


class NoExecEnv(FakeWorkspaceEnv):
    """no_exec（標準の最小構成）：生成コードを実行しない。環境の構築は要らない。AI が書いた変更は、Guard が検証して作業コピーにだけ書く。
    作業領域の隔離（workspace_isolation）は、AI が道具を持たない（ツールなし）ことと、Guard だけが書くことによる。確認コマンドは実行せず、提案として成果物に載せる。
    code_exec の仕事も、**人間が設定した方式として**、この環境では「実行しない結果」を返す（自動の切り替えではない）。"""
    name = "no-exec-env"
    executes = False

    def __init__(self, base, source=None):
        super().__init__(base, caps={"workspace_isolation": "verified"}, source=source)

    def required_caps(self, need):
        return ["workspace_isolation"] if need in ("workspace_files", "code_exec") else [need]

    def run(self, ws, command, limits):
        raise RuntimeError("no_exec の環境では、コードを実行しません")
