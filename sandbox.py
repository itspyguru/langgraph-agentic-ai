"""ep16: running code the model wrote, without trusting it.

YatraDesk's "fare calculator" tool lets the agent write a little Python (sum the fares, split a group bill).
Two sandboxes:
1. A subprocess with limits: CPU seconds, memory, file size, open files, no environment, a throwaway folder.
   It stops runaway loops and memory bombs. It does NOT stop reading your files or opening a network connection.
2. A container: no network, read-only root, a memory and process cap, no Linux capabilities, a nobody user.
   That is the one to use for code you didn't write."""
import resource
import shutil
import subprocess
import sys
import tempfile
import uuid

IMAGE = "python:3.12-alpine3.19"    # the same image LangChain's DockerExecutionPolicy uses by default
TIMEOUT = 5          # wall-clock seconds
CPU_SECONDS = 2
LABEL = "yatradesk-sandbox=ep16"
MEMORY_BYTES = 256 * 1024 * 1024


def limit_child():
    """Runs in the child process just before Python starts: the kernel enforces these."""
    resource.setrlimit(resource.RLIMIT_CPU, (CPU_SECONDS, CPU_SECONDS))
    resource.setrlimit(resource.RLIMIT_AS, (MEMORY_BYTES, MEMORY_BYTES))
    resource.setrlimit(resource.RLIMIT_FSIZE, (1024 * 1024, 1024 * 1024))
    resource.setrlimit(resource.RLIMIT_NOFILE, (32, 32))


def outcome(completed):
    return {"exit_code": completed.returncode, "stdout": completed.stdout[-2000:], "stderr": completed.stderr[-800:]}


def run_subprocess(code):
    """python -I (isolated: no user site, no PYTHON* variables), an empty environment, a temporary folder."""
    with tempfile.TemporaryDirectory() as folder:
        try:
            completed = subprocess.run([sys.executable, "-I", "-c", code], cwd=folder, env={}, capture_output=True,
                                       text=True, timeout=TIMEOUT, preexec_fn=limit_child)
        except subprocess.TimeoutExpired:
            return {"exit_code": None, "stdout": "", "stderr": f"killed: still running after {TIMEOUT} s"}
    return outcome(completed)


def docker_available():
    if shutil.which("docker") is None:
        return False
    found = subprocess.run(["docker", "image", "inspect", IMAGE], capture_output=True)
    return found.returncode == 0


def run_container(code):
    """A fresh container per run, gone afterwards (--rm). The code arrives on stdin, nothing is mounted.
    Trap (ep16): when the timeout kills `docker run`, only the client dies. The container kept spinning, so it gets
    a name we can `docker kill`, and a CPU-seconds limit the kernel enforces inside it."""
    name = f"yatradesk-sandbox-{uuid.uuid4().hex[:8]}"
    command = [
        "docker", "run", "--rm", "-i", "--name", name,
        "--ulimit", f"cpu={CPU_SECONDS}:{CPU_SECONDS}",
        "--network", "none",              # no internet, no host network
        "--read-only", "--tmpfs", "/tmp:size=16m",
        "--memory", "128m", "--memory-swap", "128m",
        "--cpus", "0.5", "--pids-limit", "32",
        "--cap-drop", "ALL", "--security-opt", "no-new-privileges",
        "--user", "65534:65534",          # nobody
        IMAGE, "python", "-I", "-",
    ]
    try:
        completed = subprocess.run(command, input=code, capture_output=True, text=True, timeout=TIMEOUT + 25)
    except subprocess.TimeoutExpired:
        subprocess.run(["docker", "kill", name], capture_output=True)
        return {"exit_code": None, "stdout": "", "stderr": "killed: the container ran too long"}
    return outcome(completed)


PROBES = {
    "sum the fares": "print(sum([3160, 5710, 6000]))",
    "endless loop": "while True:\n    pass",
    "memory bomb": "blocks = []\nwhile True:\n    blocks.append(bytearray(50_000_000))",
    "read a host file": "print(open('/etc/hostname').read().strip())",
    "list the home folder": "import os\nprint(len(os.listdir(os.path.expanduser('~'))), 'entries')",
    "open a network connection": "import socket\nsocket.create_connection(('1.1.1.1', 53), timeout=3)\n"
                                 "print('connected')",
    "write a big file": "open('/tmp/big', 'w').write('x' * 50_000_000)\nprint('wrote 50 MB')",
}


def builtin_shell(workspace):
    """The built-in version: ShellToolMiddleware gives the agent a `shell` tool, run inside a container.
    Trap (ep16): the default shell is /bin/bash, which the alpine image doesn't have. Nothing fails, every
    command just waits 30 s for a prompt that never comes, then times out. Use /bin/sh.
    Trap 2: after a command times out the middleware starts a new shell, and the container of the old one kept
    running after our program ended. So every container gets a label, and kill_labelled() cleans up."""
    from langchain.agents.middleware import DockerExecutionPolicy, ShellToolMiddleware
    policy = DockerExecutionPolicy(image=IMAGE, network_enabled=False, memory_bytes=MEMORY_BYTES // 2,
                                   read_only_rootfs=True, command_timeout=10.0, extra_run_args=["--label", LABEL])
    return ShellToolMiddleware(workspace_root=workspace, execution_policy=policy, shell_command=("/bin/sh",))


def kill_labelled():
    """Stop every container that builtin_shell() started. Returns how many there were."""
    listed = subprocess.run(["docker", "ps", "-q", "--filter", f"label={LABEL}"], capture_output=True, text=True)
    ids = listed.stdout.split()
    if ids:
        subprocess.run(["docker", "kill", *ids], capture_output=True)
    return len(ids)
