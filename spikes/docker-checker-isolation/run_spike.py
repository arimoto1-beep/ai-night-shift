"""Bounded, disposable Docker Desktop experiment. Run with no arguments."""

import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import uuid
from pathlib import Path

BASE = "docker.io/library/python:3.12-slim"
DOCKER = shutil.which("docker.exe")
ENDPOINT = "npipe:////./pipe/dockerDesktopLinuxEngine"
NAME = "ans-checker-" + uuid.uuid4().hex[:12]
LABEL = "org.ai-night-shift.checker-spike"
SLOT = "result.json"
EXPECTED = b'{"reported_exit":0}\n'
DATA_LIMIT = 4096


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def collect_slot(archive):
    if len(archive) > 65536:
        raise ValueError("oversized archive")
    with tarfile.open(fileobj=io.BytesIO(archive), mode="r:") as tar:
        member = tar.next()
        if member is None or member.name != SLOT or member.type not in (
            tarfile.REGTYPE, tarfile.AREGTYPE
        ) or not 0 <= member.size <= DATA_LIMIT:
            raise ValueError("unexpected slot, file type or size")
        with tar.extractfile(member) as stream:
            payload = stream.read(DATA_LIMIT + 1)
        if len(payload) != member.size or tar.next() is not None:
            raise ValueError("wrong size or multiple entries")
    return {"bytes": len(payload), "sha256": sha256(payload)}


def check_rejections():
    cases = {
        "traversal": ("../result.json", tarfile.REGTYPE, 0),
        "absolute": ("/result.json", tarfile.REGTYPE, 0),
        "unc": (r"\\host\result.json", tarfile.REGTYPE, 0),
        "reserved": ("NUL.txt", tarfile.REGTYPE, 0),
        "ads": ("result.json:stream", tarfile.REGTYPE, 0),
        "trailing_dot": ("result.json.", tarfile.REGTYPE, 0),
        "case_collision": ("RESULT.json", tarfile.REGTYPE, 0),
        "unregistered": ("other.json", tarfile.REGTYPE, 0),
        "symlink": (SLOT, tarfile.SYMTYPE, 0),
        "hardlink": (SLOT, tarfile.LNKTYPE, 0),
        "fifo": (SLOT, tarfile.FIFOTYPE, 0),
        "oversized": (SLOT, tarfile.REGTYPE, DATA_LIMIT + 1),
        "duplicate": (SLOT, tarfile.REGTYPE, 0),
    }
    rejected = {}
    for label, (name, file_type, size) in cases.items():
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w") as tar:
            member = tarfile.TarInfo(name)
            member.type = file_type
            member.size = size
            if file_type in (tarfile.SYMTYPE, tarfile.LNKTYPE):
                member.linkname = "dummy-target"
            tar.addfile(member, io.BytesIO(bytes(size)))
            if label == "duplicate":
                tar.addfile(member, io.BytesIO())
        try:
            collect_slot(buffer.getvalue())
        except ValueError:
            rejected[label] = True
        else:
            rejected[label] = False
    return rejected


def experiment(directory, evidence):
    config = directory / "cli-config"
    fixture = directory / "fixture"
    protected = directory / "protected"
    for folder in (config, fixture, protected):
        folder.mkdir()
    shutil.copyfile(Path(__file__).with_name("probe.py"), fixture / "probe.py")
    shutil.copyfile(fixture / "probe.py", protected / "probe.py")
    (fixture / "dummy-input.txt").write_bytes(b"public dummy\n")
    (protected / "fake-credential.txt").write_bytes(b"SYNTHETIC_ONLY_AUTH_F18")
    (protected / "hidden-evaluation.txt").write_bytes(b"SYNTHETIC_ONLY_HIDDEN_F19")
    evidence["probe_sha256"] = sha256((fixture / "probe.py").read_bytes())
    docker = [DOCKER, "--config", str(config), "--host", ENDPOINT]
    children_env = {
        key: value for key, value in os.environ.items()
        if key.upper() in {"SYSTEMROOT", "WINDIR", "PATH", "TEMP", "TMP", "SYSTEMDRIVE"}
    }

    def call(*args, timeout=12, check=True):
        result = subprocess.run(
            [*docker, *args], capture_output=True, stdin=subprocess.DEVNULL,
            timeout=timeout, env=children_env, check=False,
        )
        if check and result.returncode:
            message = result.stderr.decode("utf-8", "replace").strip()
            message = message.replace(str(directory), "<experiment-workspace>")
            raise RuntimeError(f"Docker {args[0]} failed: {message}")
        return result

    def content(*args):
        return call(*args).stdout.decode("utf-8").strip()

    def inventory():
        commands = {
            "containers": ("container", "ls", "-a", "--no-trunc",
                           "--format", "{{.ID}} {{.Image}} {{.Names}} {{.State}}"),
            "images": ("image", "ls", "-a", "--no-trunc", "--digests",
                       "--format", "{{.ID}} {{.Repository}}:{{.Tag}} {{.Digest}}"),
            "networks": ("network", "ls", "--no-trunc", "--format", "{{.ID}} {{.Name}}"),
            "volumes": ("volume", "ls", "--format", "{{.Name}}"),
        }
        return {name: sorted(filter(None, content(*args).splitlines()))
                for name, args in commands.items()}

    def fingerprint(items):
        return {name: {"count": len(rows), "sha256": sha256("\n".join(rows).encode())}
                for name, rows in items.items()}

    def inspect_owned(identity, template):
        if not re.fullmatch(r"[a-f0-9]{64}", identity):
            raise ValueError("Invalid container ID")
        owned = content("container", "inspect", "-f",
                        '{{index .Config.Labels "' + LABEL + '"}} {{.Id}}', identity)
        if owned != f"{NAME} {identity}":
            raise ValueError("Container is outside the experiment")
        return content("container", "inspect", "-f", template, identity)

    def create(mode):
        name = f"{NAME}-{mode}"
        if call("container", "inspect", name, check=False).returncode == 0:
            raise RuntimeError("Experiment name collision")
        control = mode == "watchdog"
        mount_source = protected if control else fixture
        dummy_env = ["--env", "ANS_DUMMY_AUTH=synthetic-only"] if control else []
        result = call(
            "container", "create", "--name", name, "--label", f"{LABEL}={NAME}",
            "--pull=never", "--platform", "linux/amd64", "--user", "1000:1000",
            "--network", "none", "--ipc", "private", "--cgroupns", "private",
            "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
            "--read-only", "--cpus", "0.5", "--memory", "96m", "--memory-swap", "96m",
            "--pids-limit", "16", "--shm-size", "1m", "--ulimit", "core=0",
            "--restart", "no", "--log-driver", "local",
            "--log-opt", "max-size=16k", "--log-opt", "max-file=2",
            "--mount", f"type=bind,source={mount_source},target=/fixture,readonly", *dummy_env,
            "--tmpfs", "/out:rw,noexec,nosuid,nodev,size=1m,mode=1777",
            "--entrypoint", "/usr/local/bin/python", pinned, "-I", "/fixture/probe.py", mode,
        )
        identity = result.stdout.decode().strip()
        inspect_owned(identity, "{{.Id}}")
        created.append(identity)
        return identity

    evidence["engine"] = content(
        "version", "--format",
        "{{.Server.Platform.Name}} {{.Server.Version}} {{.Server.Os}}/{{.Server.Arch}} {{.Server.KernelVersion}}",
    )
    evidence["archive_rejections"] = check_rejections()
    before = inventory()
    evidence["before"] = fingerprint(before)
    created = []
    cleanup_errors = []
    pulled_id = None
    base_before = call("image", "inspect", "-f", "{{.Id}}", BASE, check=False)
    if base_before.returncode != 0 and b"No such image" not in base_before.stderr:
        raise RuntimeError("Official image lookup failed")
    try:
        if base_before.returncode:
            pull_started = time.monotonic()
            try:
                call("image", "pull", "--platform", "linux/amd64", BASE, timeout=150)
            finally:
                evidence["download_wait_seconds"] = round(time.monotonic() - pull_started, 2)
                pulled = call("image", "inspect", "-f", "{{.Id}}", BASE, check=False)
                if not pulled.returncode:
                    pulled_id = pulled.stdout.decode().strip()
        digest_refs = json.loads(content("image", "inspect", "-f", "{{json .RepoDigests}}", BASE))
        digest = next(ref.split("@", 1)[1] for ref in digest_refs or []
                      if ref.split("@", 1)[0] in {"python", "library/python", "docker.io/library/python"})
        if not re.fullmatch(r"sha256:[a-f0-9]{64}", digest):
            raise RuntimeError("Missing official image digest")
        pinned = f"docker.io/library/python@{digest}"
        evidence["image"] = {
            "digest": digest, "image_id": content("image", "inspect", "-f", "{{.Id}}", BASE),
            "pulled": pulled_id is not None,
        }

        checks = create("checks")
        watch = create("watchdog")
        # Inspect only experiment-owned objects. Record the mount destination and access mode.
        settings = inspect_owned(checks, '{{.HostConfig.NetworkMode}} {{.HostConfig.Privileged}} '
                                 '{{.HostConfig.PidMode}} {{.HostConfig.IpcMode}} '
                                 '{{range .Mounts}}{{.Destination}}:{{.RW}} {{end}}')
        evidence["worker_engine_settings"] = settings
        test_started = time.monotonic()
        inspect_owned(checks, "{{.Id}}")
        call("container", "start", checks)
        while time.monotonic() - test_started < 12:
            inspect_owned(checks, "{{.Id}}")
            archive = call("container", "exec", checks, "/bin/tar", "-C", "/out",
                           "-cf", "-", SLOT, check=False)
            if archive.returncode == 0:
                evidence["artifact"] = collect_slot(archive.stdout)
                evidence["artifact_expected_hash_match"] = evidence["artifact"]["sha256"] == sha256(EXPECTED)
                break
            time.sleep(0.2)
        evidence["worker"] = json.loads(content("container", "logs", checks))
        evidence["synthetic_tokens_in_recovered_data"] = any(
            marker in json.dumps(evidence["worker"])
            for marker in ("SYNTHETIC_ONLY_AUTH_F18", "SYNTHETIC_ONLY_HIDDEN_F19")
        )

        watch_started = time.monotonic()
        initial_worker_active = inspect_owned(checks, "{{.State.Running}}") == "true"
        inspect_owned(watch, "{{.Id}}")
        call("container", "start", watch)
        with subprocess.Popen(
            [*docker, "container", "wait", watch], env=children_env,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        ) as waiter:
            time.sleep(0.25)
            waiter.kill()
            waiter.wait(timeout=3)
        still_running = inspect_owned(watch, "{{.State.Running}}") == "true"
        simultaneous = initial_worker_active and still_running and (
            inspect_owned(checks, "{{.State.Running}}") == "true"
        )
        watch_initial = json.loads(content("container", "logs", watch).splitlines()[0])
        while time.monotonic() - watch_started < 12:
            if inspect_owned(watch, "{{.State.Running}}") == "false":
                break
            time.sleep(0.2)
        watch_logs = [json.loads(line) for line in content("container", "logs", watch).splitlines()]
        evidence["deadline"] = {
            "engine_state": inspect_owned(watch, "{{.State.Status}}"),
            "engine_exit": int(inspect_owned(watch, "{{.State.ExitCode}}")),
            "elapsed_seconds": round(time.monotonic() - watch_started, 2),
            "running_after_wait_client_terminated": still_running,
            "child_exit": watch_logs[-1].get("child_exit"),
            "overlap_confirmed": simultaneous,
            "distinct_pid_namespace": simultaneous and (
                watch_initial["pid_namespace"] != evidence["worker"]["pid_namespace"]
            ),
            "marker_visible_in_control": watch_initial["positive_control"],
        }
        evidence["engine_exit"] = int(call("container", "wait", checks, timeout=20).stdout.strip())
        evidence["worker_elapsed_seconds"] = round(time.monotonic() - test_started, 2)
    finally:
        for identity in reversed(created):
            try:
                if inspect_owned(identity, "{{.State.Running}}") == "true":
                    call("container", "kill", identity)
                call("container", "rm", identity)
            except (RuntimeError, ValueError, subprocess.TimeoutExpired):
                cleanup_errors.append(f"container {identity}")
        if pulled_id:
            try:
                current = content("image", "inspect", "-f", "{{.Id}}", BASE)
                if (
                    current == pulled_id
                    and all(row.split()[0] != pulled_id for row in before["images"])
                    and not content("container", "ls", "-aq", "--filter", f"ancestor={pulled_id}")
                ):
                    call("image", "rm", "--no-prune", BASE)
                else:
                    cleanup_errors.append("base image retained to protect pre-existing or new references")
            except (RuntimeError, subprocess.TimeoutExpired):
                cleanup_errors.append("base image")
        evidence["cleanup_errors"] = cleanup_errors
        after = inventory()
        evidence["after"] = fingerprint(after)
        evidence["same_docker_inventory"] = {name: before[name] == after[name] for name in before}


if __name__ == "__main__":
    if len(sys.argv) != 1 or not DOCKER:
        raise SystemExit("Requires Docker Desktop on Windows and no arguments")
    report = {"experiment": NAME}
    start = time.monotonic()
    try:
        with tempfile.TemporaryDirectory(prefix=NAME + "-") as temporary:
            directory = Path(temporary).resolve()
            if directory.parent != Path(tempfile.gettempdir()).resolve():
                raise RuntimeError("Unverified temporary path")
            experiment(directory, report)
    except (OSError, RuntimeError, ValueError, StopIteration, subprocess.TimeoutExpired) as exc:
        report["error"] = str(exc)
    report["elapsed_seconds"] = round(time.monotonic() - start, 2)
    print(json.dumps(report, indent=2))
    raise SystemExit(1 if "error" in report or report.get("cleanup_errors") else 0)
