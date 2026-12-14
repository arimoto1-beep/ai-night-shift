"""環境の調査（N-2。読み取りのみ）。その環境で、実行を伴う方式の素材（OS の機能）が使えそうかを、何も変更せずに調べる。
個人の開発機でも、将来の会社の環境でも、同じように実行できる。**管理者権限・専用アカウント・OS の隔離機能が使えるとは仮定しない**（調べて、分かる範囲だけ報告する）。
プロファイルの作成・アカウントの作成・設定の変更・ネットワークの接続・ファイルの書き込み（結果の保存を除く）は、行わない。
分からないこと（実際に作らないと分からないこと）は「未確認」と報告し、実際の確認（能力のプローブ）は、別に承認を得て行う。"""
import os
import platform
import shutil
import subprocess
import sys

TOOLS = ("git", "python", "pip", "node", "npm", "java", "dotnet", "make")


class RealHost:
    """読み取りだけの窓口。変更を伴う操作は、ここにない。"""

    def system(self):
        return platform.system()

    def release(self):
        return platform.release()

    def python(self):
        return sys.version.split()[0]

    def read_text(self, path):
        try:
            with open(path, encoding="utf-8", errors="replace") as f:
                return f.read()
        except OSError:
            return None

    def which(self, name):
        return shutil.which(name)

    def is_elevated(self):
        try:
            if os.name == "nt":
                import ctypes
                return bool(ctypes.windll.shell32.IsUserAnAdmin())
            return os.geteuid() == 0
        except Exception:
            return None

    def in_admin_group(self):
        try:
            if os.name == "nt":
                out = subprocess.run(["whoami", "/groups"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=15).stdout.decode("utf-8", "replace")
                return "S-1-5-32-544" in out
            out = subprocess.run(["id", "-nG"], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=15).stdout.decode()
            return any(g in out.split() for g in ("sudo", "wheel", "admin", "root"))
        except Exception:
            return None

    def win_api(self, dll, symbol):
        try:
            import ctypes
            return hasattr(ctypes.WinDLL(dll), symbol)
        except Exception:
            return None

    def win_appcontainer_sid_derivable(self):
        """AppContainer の SID を計算できるか（プロファイルは作らない。読み取りのみ）。"""
        try:
            import ctypes
            from ctypes import wintypes
            sid = ctypes.c_void_p()
            hr = ctypes.WinDLL("userenv").DeriveAppContainerSidFromAppContainerName("ans-survey-readonly", ctypes.byref(sid))
            if hr == 0 and sid:
                ctypes.WinDLL("advapi32").FreeSid(sid)
            return hr == 0
        except Exception:
            return None

    def win_registry_key_exists(self, path):
        try:
            import winreg
            winreg.CloseKey(winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, path))
            return True
        except FileNotFoundError:
            return False
        except Exception:
            return None

    def landlock_abi(self):
        """Landlock の版（バージョンの問い合わせだけ。何も作らない）。使えなければ None。"""
        try:
            import ctypes
            libc = ctypes.CDLL(None, use_errno=True)
            r = libc.syscall(444, None, 0, 1)         # landlock_create_ruleset(NULL, 0, LANDLOCK_CREATE_RULESET_VERSION)
            return r if r > 0 else None
        except Exception:
            return None


def _it(i, label, value, detail="", **kw):
    return dict({"id": i, "label": label, "value": value, "detail": detail}, **kw)      # value：True／False／None（未確認）／文字列


def survey(host=None):
    h = host or RealHost()
    sysname = h.system()
    items = [_it("os", "OS", sysname, f"{sysname} {h.release()}"), _it("python", "Python（AI夜勤が使う）", h.python())]
    el, adm = h.is_elevated(), h.in_admin_group()
    items += [_it("elevated", "いま管理者権限で動いている", el), _it("admin_group", "管理者グループに所属している", adm,
                                                                    "所属していても、昇格できるか・会社が許すかは別（仮定しない）")]
    if sysname == "Windows":
        job = bool(h.win_api("kernel32", "CreateJobObjectW") and h.win_api("kernel32", "SetInformationJobObject"))
        ac = bool(h.win_api("userenv", "CreateAppContainerProfile") and h.win_api("userenv", "DeriveAppContainerSidFromAppContainerName"))
        items += [
            _it("win_job", "ジョブオブジェクトの API（資源の制限・強制停止の素材）", job, "API があることだけ。作成・動作は試していない"),
            _it("win_appcontainer_api", "AppContainer の API（ファイル・通信の許可リストの素材）", ac, "API があることだけ"),
            _it("win_appcontainer_sid", "AppContainer の SID を計算できる（読み取りのみ）", h.win_appcontainer_sid_derivable() if ac else None),
            _it("win_appcontainer_create", "AppContainer を作成できる", None, "作成は設定の変更にあたるため、調査では試さない（未確認。会社の方針でも変わる）"),
            _it("win_applocker", "AppLocker の規則がある（実行の制限の可能性）", h.win_registry_key_exists(r"SOFTWARE\Policies\Microsoft\Windows\SrpV2"), "規則があれば、実行できるプログラムが制限される可能性"),
            _it("win_firewall_user_rule", "ユーザー別のファイアウォール規則（専用アカウントの通信の遮断）", None, "設定には管理者権限が要る（調査では試さない）"),
        ]
    elif sysname == "Linux":
        lsm = h.read_text("/sys/kernel/security/lsm") or ""
        status = h.read_text("/proc/self/status") or ""
        abi = h.landlock_abi()
        items += [
            _it("linux_kernel", "カーネル", h.release()),
            _it("linux_landlock", "Landlock（ファイルの許可リスト。管理者権限不要）", bool(abi) or ("landlock" in lsm), f"版 {abi}" if abi else ("有効な LSM に含まれる" if "landlock" in lsm else "使えない見込み"),
                abi=abi),
            _it("linux_seccomp", "seccomp（通信の遮断などの素材。管理者権限不要）", "Seccomp:" in status, "対応していれば /proc/self/status に項目がある"),
            _it("linux_userns_hint", "一般ユーザーの名前空間（参考。前提にしない）", None,
                "max_user_namespaces=" + (h.read_text("/proc/sys/user/max_user_namespaces") or "?").strip()
                + ", apparmor_restrict_unprivileged_userns=" + (h.read_text("/proc/sys/kernel/apparmor_restrict_unprivileged_userns") or "?").strip()
                + "（実際に作れるかは、試さないと分からない）"),
            _it("linux_sudo", "sudo コマンドがある（専用アカウントの作成の可能性。使えるとは仮定しない）", bool(h.which("sudo"))),
        ]
    tools = {t: h.which(t) for t in TOOLS}
    items.append(_it("tools", "対象プロジェクトが使う可能性のある既存のツール（PATH にあるもの）", sorted(t for t, p in tools.items() if p), "対象側の仕様に従う。AI夜勤は持ち込まない"))
    return {"items": items, "candidates": candidates(items), "assumed": "管理者権限・専用アカウント・OS の隔離機能・仮想環境が使えるとは仮定していない"}


def candidates(items):
    """調査の結果から、実行方式の見込みを示す（ENV_NATIVE_DESIGN §4）。見込みであり、有効にするには、その環境でのプローブが要る。"""
    v = {i["id"]: i["value"] for i in items}
    out = [{"mode": "no_exec", "outlook": "使える", "reason": "前提なし（実行しない。差分と確認コマンドの提案を成果物にし、人間が既存の環境で確認）"}]
    if v.get("os") == "Windows":
        if v.get("win_job") and v.get("win_appcontainer_api"):
            note = "API はある。作成の可否と、作業領域・ツールチェーンへの許可の付与は未確認"
            if v.get("win_applocker"):
                note += "。AppLocker の規則があり、制限される可能性"
            out.append({"mode": "ネイティブ（ユーザー権限：ジョブオブジェクト＋AppContainer）", "outlook": "見込みあり（未確認）", "reason": note})
        else:
            out.append({"mode": "ネイティブ（ユーザー権限）", "outlook": "使えない見込み", "reason": "必要な API が見つからない"})
    elif v.get("os") == "Linux":
        if v.get("linux_landlock") and v.get("linux_seccomp"):
            out.append({"mode": "ネイティブ（一般ユーザー：Landlock＋seccomp＋rlimit）", "outlook": "見込みあり（未確認）", "reason": "ファイルの許可リストと通信の遮断の素材がある。実際の動作は未確認"})
        else:
            out.append({"mode": "ネイティブ（一般ユーザー）", "outlook": "一部のみ", "reason": "資源の制限・強制停止は可能。ファイル・通信の制限の素材が不足"})
    out.append({"mode": "専用アカウント＋権限・通信の規則", "outlook": "管理者権限が一度必要（仮定しない）",
                "reason": f"いまの権限：昇格={v.get('elevated')}、管理者グループ={v.get('admin_group')}。会社の許可が要る"})
    out.append({"mode": "会社が許可済みの隔離環境（CI など）", "outlook": "前提にしない", "reason": "この調査では分からない"})
    out.append({"mode": "仮想環境・コンテナ（WSL2・Docker・bubblewrap など）", "outlook": "前提にしない", "reason": "個人環境用の任意のバックエンドとしてのみ維持"})
    return out
