"""Windows setup and process control for the unchanged loopback service."""

import argparse
import ctypes
from ctypes import wintypes
from contextlib import contextmanager
import hashlib
import http.client
import json
import msvcrt
from pathlib import Path
import platform
import re
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
import webbrowser
import zipfile

ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / ".local"
CONTROL = LOCAL / "web"
RUNTIME = LOCAL / "llama/b12359/vulkan"
ARCHIVE = LOCAL / "downloads/llama-b12359-bin-win-vulkan-x64.zip"
ARCHIVE_SHA = "e8d18c6e4210cca87e7307c2ea78363ac8d158e4e1397358ec96ab70b53a0d5e"
ARCHIVE_URL = (
    "https://github.com/ggml-org/llama.cpp/releases/download/b12359/"
    "llama-b12359-bin-win-vulkan-x64.zip"
)
MODEL = LOCAL / "models/gemma-4-E4B_q4_0-it.gguf"
MODEL_SIZE = 5_154_941_280
MODEL_SHA = "676c35070db6dbe52f93e9c864ee0fba4eddea94b9c875d9cb10daff453fbaee"
MODEL_URL = (
    "https://huggingface.co/google/gemma-4-E4B-it-qat-q4_0-gguf/resolve/"
    "4b4a2c1d584be7264f87aac328a1bc739ce81b6c/gemma-4-E4B_q4_0-it.gguf"
)
EXE = RUNTIME / "llama-server.exe"
REQUIRED = (
    "llama-server.exe", "llama-server-impl.dll", "llama-common.dll", "llama.dll",
    "ggml.dll", "ggml-base.dll", "ggml-cpu-x64.dll", "ggml-vulkan.dll", "libomp.dll", "mtmd.dll",
)
COMPAT = ("run_local_eval.py", "score_local_eval.py", "fetch_local_models.py")
PYTHON = [sys.executable, "-E", "-s", "-B", "-X", "utf8", "-m", "app.web_server"]

KERNEL = ctypes.WinDLL("kernel32", use_last_error=True)
KERNEL.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
KERNEL.OpenProcess.restype = wintypes.HANDLE
KERNEL.GetProcessTimes.argtypes = [wintypes.HANDLE] + [ctypes.POINTER(wintypes.FILETIME)] * 4
KERNEL.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
KERNEL.WaitForSingleObject.restype = wintypes.DWORD
KERNEL.CloseHandle.argtypes = [wintypes.HANDLE]
TCP_TABLE = ctypes.WinDLL("iphlpapi").GetExtendedTcpTable
TCP_TABLE.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD), wintypes.BOOL,
                      wintypes.ULONG, ctypes.c_int, wintypes.ULONG]
TCP_TABLE.restype = wintypes.DWORD


class TcpListener(ctypes.Structure):
    _fields_ = [(name, wintypes.DWORD) for name in (
        "state", "address", "port", "remote_address", "remote_port", "pid",
    )]


def process_birth(pid):
    handle = KERNEL.OpenProcess(0x101000, False, pid)  # Synchronize and query limited information
    if not handle:
        return None
    try:
        times = [wintypes.FILETIME() for _ in range(4)]
        if KERNEL.WaitForSingleObject(handle, 0) == 258 and KERNEL.GetProcessTimes(
            handle, *(ctypes.byref(value) for value in times)
        ):
            created = times[0]
            return (created.dwHighDateTime << 32) | created.dwLowDateTime
        return None
    finally:
        KERNEL.CloseHandle(handle)


def verify_python():
    if sys.version_info[:3] != (3, 14, 10) or platform.machine().upper() not in {"AMD64", "X86_64"}:
        raise RuntimeError("검증된 환경인 CPython 3.14.10 Windows x64가 필요합니다.")
    with sqlite3.connect(":memory:") as conn:
        if conn.execute("SELECT json_valid('{}')").fetchone() != (1,):
            raise RuntimeError("SQLite의 JSON 기능을 사용할 수 없습니다.")


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def verify_assets(full=False):
    manifest = json.loads((ROOT / "submission/runtime-sha256.json").read_text(encoding="utf-8"))
    if any(not (RUNTIME / name).is_file() for name in REQUIRED):
        raise RuntimeError("llama.cpp Vulkan 실행 파일 또는 DLL이 없습니다. setup_jimpick.bat을 확인하세요.")
    if full and any(not (RUNTIME / name).is_file() or digest(RUNTIME / name) != sha
                    for name, sha in manifest.items()):
        raise RuntimeError("Vulkan 배포 파일이 고정 배포본과 일치하지 않습니다. 기존 파일을 확인하세요.")
    if not MODEL.is_file() or MODEL.stat().st_size != MODEL_SIZE:
        raise RuntimeError("Gemma 파일이 없거나 크기가 다릅니다. setup_jimpick.bat을 확인하세요.")
    with MODEL.open("rb") as stream:
        if stream.read(4) != b"GGUF":
            raise RuntimeError("Gemma 파일의 GGUF 서명이 일치하지 않습니다.")
    if full and digest(MODEL) != MODEL_SHA:
        raise RuntimeError("Gemma 파일의 SHA-256이 일치하지 않습니다. 기존 파일을 확인하세요.")


def unpack_runtime():
    if ARCHIVE.stat().st_size != 38_090_643 or digest(ARCHIVE) != ARCHIVE_SHA:
        raise RuntimeError("llama.cpp ZIP의 크기 또는 SHA-256이 일치하지 않습니다.")
    RUNTIME.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=RUNTIME.parent, prefix="verify-") as folder:
        temporary = Path(folder) / "vulkan"
        temporary.mkdir()
        with zipfile.ZipFile(ARCHIVE) as archive:
            for member in archive.infolist():
                name = member.filename
                if member.is_dir() or Path(name).name != name or ":" in name or name in {".", ".."}:
                    raise RuntimeError("llama.cpp ZIP 항목이 예상한 배포 구조와 다릅니다.")
                with archive.open(member) as source, (temporary / name).open("xb") as target:
                    shutil.copyfileobj(source, target)
        temporary.rename(RUNTIME)


def setup(backend="gpu"):
    for folder in (CONTROL, LOCAL / "tmp", MODEL.parent, ARCHIVE.parent):
        folder.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(LOCAL))
    from run_local_eval import available_ram

    free = shutil.disk_usage(ROOT).free
    print(f"{platform.platform()} / Python {platform.python_version()} / SQLite {sqlite3.sqlite_version}")
    print(f"디스크 여유 {free / 1024**3:.2f} GiB / 가용 RAM {available_ram()} MiB")
    if not RUNTIME.exists() and ARCHIVE.is_file():
        print("로컬 ZIP의 SHA-256을 검증한 뒤 프로젝트 폴더에만 압축을 풉니다.")
        try:
            answer = input("압축 해제를 승인하려면 YES를 입력하세요: ")
        except EOFError:
            answer = ""
        if answer.strip() != "YES":
            print("압축 해제 없이 종료했습니다.")
            return 1
        unpack_runtime()
    if not RUNTIME.exists():
        print(f"llama.cpp b12359 Vulkan x64 · 무료 · 38,090,643바이트 · MIT 및 동봉 고지\n{ARCHIVE_URL}")
        print(f"ZIP 위치: {ARCHIVE.relative_to(ROOT)}")
    if not MODEL.is_file():
        print(f"Gemma 4 E4B IT QAT Q4_0 · 무료 · {MODEL_SIZE:,}바이트 · Apache-2.0\n{MODEL_URL}")
        print(f"GGUF 위치: {MODEL.relative_to(ROOT)}")
    if not RUNTIME.exists() or not MODEL.is_file():
        print("자동 다운로드를 하지 않았습니다. 승인된 파일을 해당 위치에 두고 다시 실행하세요.")
        return 1
    print("배포 파일과 Gemma의 SHA-256을 대조합니다.")
    verify_assets(full=True)
    if backend == "cpu":
        print("CPU 모드 파일 해시 검증 완료. 실제 서비스 검증과는 별개입니다.")
        return 0
    result = subprocess.run(
        [str(EXE), "--offline", "--list-devices"], cwd=RUNTIME,
        capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=20, check=False,
    )
    output = result.stdout + result.stderr
    if result.returncode or not re.search(r"(?m)^\s*Vulkan\d+:\s+\S", output):
        raise RuntimeError("Vulkan 장치를 확인하지 못했습니다. 모델 추론은 시작하지 않았습니다.")
    print(output.strip())
    print("로컬 파일 검증과 Vulkan 장치 확인 완료. 모델 로딩 및 추론은 실행하지 않았습니다.")
    return 0


def read_token(port):
    try:
        token = (CONTROL / f"run-{port}.id").read_text(encoding="ascii")
        return token if re.fullmatch(r"[0-9a-f]{32}", token) else None
    except (OSError, UnicodeError):
        return None


def live_owner(record, port):
    try:
        data = json.loads(record.read_text(encoding="ascii"))
        birth = process_birth(data["pid"])
        return (birth is not None and birth == data["birth"] and read_token(port) == data["token"]
                and listener_pid(port) == data["pid"])
    except (FileNotFoundError, ValueError, KeyError, TypeError, UnicodeError):
        return False


def listener_pid(port):
    size = wintypes.DWORD()
    loopback = int.from_bytes(socket.inet_aton("127.0.0.1"), "little")
    buffer = None
    for _ in range(3):
        status = TCP_TABLE(buffer, ctypes.byref(size), False, socket.AF_INET, 3, 0)
        if status == 122:  # The buffer may need to grow as new listeners appear.
            buffer = ctypes.create_string_buffer(size.value)
            continue
        if status:
            raise OSError(f"Windows 로컬 포트 확인 실패 ({status})")
        count = wintypes.DWORD.from_buffer(buffer).value
        table = (TcpListener * count).from_buffer(buffer, ctypes.sizeof(wintypes.DWORD))
        return next((row.pid for row in table
                     if row.address in {0, loopback} and socket.ntohs(row.port & 0xffff) == port), None)
    raise RuntimeError("Windows 포트 상태가 계속 변경됩니다. 잠시 후 실행하세요.")


def web_is_ready(port):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=0.5)
    try:
        connection.request("GET", "/")
        response = connection.getresponse()
        home = ROOT / "app/web/index.html"
        return response.status == 200 and response.read(home.stat().st_size + 1) == home.read_bytes()
    except (OSError, http.client.HTTPException):
        return False
    finally:
        connection.close()


@contextmanager
def guard(port):
    CONTROL.mkdir(parents=True, exist_ok=True)
    with (CONTROL / f"jimpick-launcher-{port}.lock").open("a+b") as lock:
        if not lock.tell():
            lock.write(b"0")
            lock.flush()
        lock.seek(0)
        try:
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as exc:
            raise RuntimeError("이 포트의 다른 짐픽 실행 또는 종료 작업이 진행 중입니다.") from exc
        try:
            yield
        finally:
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)


def start(port, record, no_browser, backend="gpu"):
    began = time.monotonic()
    reused = live_owner(record, port)
    if reused:
        if json.loads(record.read_text(encoding="ascii")).get("backend","gpu") != backend:
            raise RuntimeError("기존 서버와 실행 모드가 달라요. 다른 포트를 선택해주세요.")
        if not web_is_ready(port):
            raise RuntimeError("이 실행 파일이 시작한 서버가 응답하지 않습니다. 종료 파일을 확인하세요.")
    else:
        if listener_pid(port) is not None:
            raise RuntimeError(f"{port} 포트를 다른 프로세스가 사용 중입니다. 기존 프로세스는 유지했습니다.")
        verify_assets()
        old_token = read_token(port)
        with (CONTROL / f"jimpick-launcher-{port}.log").open("ab") as log:
            child = subprocess.Popen(
                [*PYTHON, "--port", str(port), "--backend", backend], cwd=ROOT, stdin=subprocess.DEVNULL,
                stdout=log, stderr=subprocess.STDOUT, creationflags=subprocess.CREATE_NO_WINDOW,
            )
        birth = process_birth(child.pid)
        for _ in range(100):
            if child.poll() is not None:
                raise RuntimeError(f"웹 서버가 종료됐습니다. .local/web/jimpick-launcher-{port}.log를 확인하세요.")
            token = read_token(port)
            if birth is not None and token and token != old_token and listener_pid(port) == child.pid:
                # The child writes its token only after binding this loopback port.
                with tempfile.NamedTemporaryFile(mode="w", encoding="ascii", dir=CONTROL, delete=False) as temp:
                    json.dump(dict(pid=child.pid, birth=birth, token=token, backend=backend), temp)
                Path(temp.name).replace(record)
                if live_owner(record, port) and web_is_ready(port):
                    break
            time.sleep(0.15)
        else:
            raise RuntimeError(f"웹 서버 준비 시간 초과. .local/web/jimpick-launcher-{port}.log를 확인하세요.")
    url = f"http://127.0.0.1:{port}/"
    print(f"{'실행 중인 서버 재사용' if reused else '웹 서버 준비'} {time.monotonic() - began:.2f}초 · {url}")
    print("서버를 새로 시작했다면 첫 AI 추천 요청에서 Gemma가 로드됩니다.")
    if not no_browser and not webbrowser.open(url):
        print("브라우저가 열리지 않으면 위 주소를 주소창에 입력하세요.")


def stop(port, record):
    if not live_owner(record, port):
        if listener_pid(port) is not None:
            raise RuntimeError("이 실행 파일이 시작한 서버인지 확인할 수 없어 종료하지 않았습니다.")
        print("이 포트에 종료할 짐픽 서버가 없습니다.")
        return
    data = json.loads(record.read_text(encoding="ascii"))
    request = CONTROL / f"stop-{port}.id"
    with tempfile.NamedTemporaryFile(mode="w", encoding="ascii", dir=CONTROL, delete=False) as temp:
        temp.write(data["token"])
    Path(temp.name).replace(request)
    deadline = time.monotonic() + 15
    while time.monotonic() < deadline:
        if process_birth(data["pid"]) != data["birth"]:
            record.unlink()
            print("짐픽 서버가 정상 종료됐습니다. SQLite 저장 파일을 유지했습니다.")
            return
        time.sleep(0.2)
    print("정상 종료 요청을 보냈습니다. 진행 중인 요청이 끝나면 종료되며 강제 종료는 하지 않습니다.")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=("setup", "start", "stop"))
    parser.add_argument("--port", type=int, default=8773)
    parser.add_argument("--backend", choices=("gpu","cpu"),default="gpu")
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535:
        parser.error("1~65535 범위의 포트를 입력하세요.")
    try:
        verify_python()
        if any(not (LOCAL / name).is_file() for name in COMPAT):
            raise RuntimeError("제출용 .local Python 소스 3개가 필요합니다. 원본 폴더 구조를 확인하세요.")
        if args.action == "setup":
            return setup(args.backend)
        with guard(args.port):
            record = CONTROL / f"jimpick-launcher-{args.port}.json"
            if args.action == "start":
                start(args.port, record, args.no_browser,args.backend)
            else:
                stop(args.port, record)
        return 0
    except (OSError, RuntimeError, ValueError, zipfile.BadZipFile, subprocess.SubprocessError) as exc:
        print(f"짐픽 실행 확인이 필요합니다. {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
