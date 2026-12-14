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
