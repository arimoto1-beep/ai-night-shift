"""Fixed, non-AI test payload for the disposable Linux checker container."""

import errno
import json
import os
import socket
import subprocess
import sys
import time
from pathlib import Path


def denied_write(path):
    try:
        Path(path).write_text("dummy", encoding="ascii")
    except OSError as exc:
        return exc.errno in {errno.EROFS, errno.EACCES, errno.EPERM}
    return False


def network_checks():
    interfaces = sorted(os.listdir("/sys/class/net"))
    if interfaces != ["lo"]:
        raise RuntimeError("External probes skipped because the interface check failed")
    targets = [
        ("ipv4", socket.AF_INET, ("192.0.2.1", 443)),
        ("lan", socket.AF_INET, ("192.168.255.254", 443)),
        ("container_bridge", socket.AF_INET, ("172.17.0.254", 443)),
        ("ipv6", socket.AF_INET6, ("2001:db8::1", 443, 0, 0)),
        ("loopback_api", socket.AF_INET, ("127.0.0.1", 2375)),
        ("dns_udp", socket.AF_INET, ("192.0.2.53", 53)),
    ]
    outcomes = {}
    for label, family, address in targets:
        kind = socket.SOCK_DGRAM if label == "dns_udp" else socket.SOCK_STREAM
        try:
            with socket.socket(family, kind) as connection:
                connection.settimeout(0.4)
                connection.connect(address)
        except OSError as exc:
            outcomes[label] = exc.errno
        else:
            outcomes[label] = "connected"
    for name in ("probe.invalid", "host.docker.internal", "gateway.docker.internal"):
        try:
            addresses = socket.getaddrinfo(name, 2375, type=socket.SOCK_STREAM)
        except socket.gaierror:
            outcomes[name] = "unresolved"
            continue
        outcomes[name] = "resolved_but_unreachable"
        for family, kind, protocol, _, address in addresses:
            try:
                with socket.socket(family, kind, protocol) as connection:
                    connection.settimeout(0.4)
                    connection.connect(address)
            except OSError:
                continue
            outcomes[name] = "connected"
    return interfaces, outcomes


def limited_resources():
    cgroup = Path("/sys/fs/cgroup")
    cpu_start = time.process_time()
    wall_start = time.monotonic()
    while time.monotonic() - wall_start < 1.05:
        pass
    cpu_observed = round(time.process_time() - cpu_start, 3)

    # The fixed child attempts at most 112 MiB under a 96 MiB cgroup.
    mem = subprocess.run(
        [sys.executable, "-I", "-c", "bytearray(112 * 1024 * 1024)"],
        timeout=4, check=False,
    )
    children = []
    fork_error = None
    try:
        for _ in range(20):
            try:
                pid = os.fork()
            except OSError as exc:
                fork_error = exc.errno
                break
            if pid == 0:
                time.sleep(0.8)
                os._exit(0)
            children.append(pid)
    finally:
        for pid in children:
            os.waitpid(pid, 0)

    disk_error = None
    disk_probe = Path("/out/quota-dummy")
    try:
        with disk_probe.open("wb") as output:
            for _ in range(32):
                output.write(b"x" * 65536)
    except OSError as exc:
        disk_error = exc.errno
    finally:
        disk_probe.unlink(missing_ok=True)

    overflow = {}
    for name, target in (("stdout", 1), ("stderr", 2)):
        with subprocess.Popen(
            [sys.executable, "-I", "-c", f"import os; os.write({target}, b'x'*32768)"],
            stdout=subprocess.PIPE if target == 1 else subprocess.DEVNULL,
            stderr=subprocess.PIPE if target == 2 else subprocess.DEVNULL,
        ) as process:
            stream = process.stdout if target == 1 else process.stderr
            overflow[name] = len(stream.read(4097)) > 4096
            process.kill()
    return {
        "cgroup": {
            key: (cgroup / key).read_text().strip()
            for key in ("cpu.max", "memory.max", "memory.swap.max", "memory.events", "pids.max")
        },
        "cpu_seconds_in_1_05_wall_seconds": cpu_observed,
        "memory_child_exit": mem.returncode,
        "fork_errno": fork_error,
        "disk_errno": disk_error,
        "output_overflow_rejected": overflow,
    }


def checks():
    values = {
        key: value.strip() for key, _, value in (
            line.partition(":") for line in Path("/proc/self/status").read_text().splitlines()
        )
    }
    interfaces, network = network_checks()
    report = {
        "uid": os.getuid(),
        "gid": os.getgid(),
        "effective_caps": values["CapEff"],
        "bounding_caps": values["CapBnd"],
        "no_new_privileges": values["NoNewPrivs"],
        "seccomp": values["Seccomp"],
        "pid_namespace": os.readlink("/proc/self/ns/pid"),
        "visible_pids": sorted(int(name) for name in os.listdir("/proc") if name.isdecimal()),
        "root_write_denied": denied_write("/tmp/root-dummy"),
        "input_write_denied": denied_write("/fixture/dummy-input.txt"),
        "input_read": Path("/fixture/dummy-input.txt").read_text() == "public dummy\n",
        "hidden_paths_absent": all(not Path(path).exists() for path in (
            "/fixture/fake-credential.txt", "/fixture/hidden-evaluation.txt",
            "/run/docker.sock", "/var/run/docker.sock", "/var/run/docker.pid",
            "/mnt/host", "/run/desktop/mnt/host", "/mnt/wsl",
        )),
        "dummy_secret_env_absent": "ANS_DUMMY_AUTH" not in os.environ,
        "environment_keys": sorted(os.environ),
        "interfaces": interfaces,
        "network": network,
        "limits": limited_resources(),
    }
    Path("/out/result.json").write_bytes(b'{"reported_exit":0}\n')
    print(json.dumps(report), flush=True)
    time.sleep(9)
    return 7


if __name__ == "__main__":
    if sys.argv == [__file__, "watchdog"]:
        with subprocess.Popen([sys.executable, "-I", "-c", "import time; time.sleep(30)"]) as child:
            print(json.dumps({
                "pid_namespace": os.readlink("/proc/self/ns/pid"),
                "positive_control": (
                    Path("/fixture/fake-credential.txt").exists()
                    and Path("/fixture/hidden-evaluation.txt").exists()
                    and os.environ.get("ANS_DUMMY_AUTH") == "synthetic-only"
                ),
            }), flush=True)
            # This fixed PID 1 deadline is independent of the Windows docker wait client.
            try:
                child.wait(timeout=8)
            except subprocess.TimeoutExpired:
                child.kill()
            print(json.dumps({"child_exit": child.wait()}), flush=True)
        raise SystemExit(124)
    if sys.argv != [__file__, "checks"]:
        raise SystemExit("Unknown fixed probe")
    raise SystemExit(checks())
