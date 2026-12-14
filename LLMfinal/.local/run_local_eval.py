"""Run the approved local development comparison with the existing role-split design."""
import argparse
import ast
import ctypes
import ctypes.wintypes as wt
import gzip
import hashlib
import json
import math
import re
import socket
import subprocess
import threading
import time
import unicodedata
import urllib.error
import urllib.request
from pathlib import Path

from fetch_local_models import MODELS


LOCAL = Path(__file__).resolve().parent
ROOT = LOCAL.parent
SERVER = LOCAL / "llama/b12359/vulkan/llama-server.exe"
FROZEN_SHA = "43794fc01bc2e433926d6f2ee9b22135d974f1246f5da17319be871d88fdad20"
CONTEXT = 4096
OUTPUT = 768
PARALLEL = 1
GENERATION = dict(temperature=0, top_p=1, top_k=0, min_p=0, seed=42,
                  repeat_penalty=1.0, cache_prompt=False)
GIB = 1024**3
MIB = 1024**2
PACK_CASES = tuple(f"D{i:02d}" for i in range(1, 11)) + (
    "C1", "C2", "C3", "C4", "C5", "S1", "S2",
)
CHANGE_CASES = ("M1", "M4")


def freeze_inputs():
    directory = ROOT / "evaluation/pilot/colab"
    notebook = directory / "packing-pilot-role-split.ipynb"
    source = ast.parse("".join(json.loads(notebook.read_text(encoding="utf-8"))["cells"][4]["source"]))
    wanted = {"obj", "arr", "string", "enum", "name_key", "name_index", "resolve_selection",
              "blocking_reasons", "quantity_for", "basic_recommendations"}
    nodes = [node for node in source.body if
             isinstance(node, ast.FunctionDef) and node.name in wanted or
             isinstance(node, ast.Assign) and any(isinstance(t, ast.Name) and
                 t.id in {"COMPACT", "PACK_PROMPT"} for t in node.targets)]
    funcs = {"re": re, "unicodedata": unicodedata}
    exec(compile(ast.Module(body=nodes, type_ignores=[]), str(notebook), "exec"), funcs)
    raw = (directory / "pilot-dev.json.gz").read_bytes()
    assert hashlib.sha256(raw).hexdigest() == FROZEN_SHA
    data = json.loads(gzip.decompress(raw))
    live = json.loads((ROOT / "data/catalog.json").read_text(encoding="utf-8"))["items"]
    assert live == data["catalog"] and len(live) == len({x["id"] for x in live}) == 206
    assert len(data["gold"]) == 10
    originals = {j["case"]: j for j in data["jobs"] if j["variant"] == "main"}
    index = {x["id"]: x for x in live}
    case_data = {}
    jobs = []
    prompt = (funcs["PACK_PROMPT"]
              .replace("items의 id로 정확히 복사합니다", "items의 id 필드에 실제 품목명만 정확히 복사합니다")
              .replace("예시 ID를 현재 입력에 복사하지 마세요", "예시 품목명을 현재 입력에 복사하지 마세요")
              .replace('"id":"IT9901"', '"id":"손전등"'))
    prompt += "\npython_basic은 Python이 이미 선택했습니다. 이를 반복하지 말고 여행자의 특별 조건에 필요한 추가 품목과 신규 품목만 선택하세요."
    schema = funcs["COMPACT"]
    schema["properties"]["items"]["items"]["properties"]["id"] = funcs["string"]()
    for case in PACK_CASES:
        payload = json.loads(originals[case]["messages"][1]["content"])
        pairs = payload["catalog"]
        assert len(pairs) == len({i for i, _ in pairs}) == 206
        assert all(index[i]["name"] == name for i, name in pairs)
        blocked = funcs["blocking_reasons"](payload["trip"], live)
        basic = funcs["basic_recommendations"](payload["trip"], live, blocked)
        case_data[case] = {"trip": payload["trip"], "basic": basic, "blocked": blocked, "context": payload["context"]}
        payload["python_basic"] = [index[i]["name"] for i in basic]
        payload["catalog"] = "\n".join(f"{i} {name}" for i, name in pairs)
        messages = [dict(role="system", content=prompt),
                    dict(role="user", content=json.dumps(payload, ensure_ascii=False, separators=(",", ":")))]
        jobs.append(dict(case=case, messages=messages, schema=schema))
    change_schema = funcs["obj"]({
        "target": funcs["enum"]("days", "activities", "purposes", "baggage"),
        "after": {"anyOf": [
            {"type": "integer", "minimum": 1}, funcs["arr"](funcs["string"]()),
            funcs["enum"]("기내", "혼합", "위탁", "미정"), {"type": "null"},
        ]},
        "needs_confirmation": {"type": "boolean"},
    })
    for case in CHANGE_CASES:
        previous = originals[case]
        jobs.append(dict(case=case, messages=previous["messages"], schema=change_schema))
    return data, funcs, jobs, case_data


class MemoryStatus(ctypes.Structure):
    _fields_ = [("length", wt.DWORD), ("load", wt.DWORD)] + [
        (field, ctypes.c_ulonglong) for field in (
            "total_phys", "available_phys", "total_page", "available_page",
            "total_virtual", "available_virtual", "available_extended_virtual",
        )
    ]


class ProcessMemory(ctypes.Structure):
    _fields_ = [("size", wt.DWORD), ("fault_count", wt.DWORD)] + [
        (field, ctypes.c_size_t) for field in (
            "peak_working", "working", "peak_quota_paged", "quota_paged", "peak_quota_nonpaged",
            "quota_nonpaged", "pagefile", "peak_pagefile", "private",
        )
    ]


def available_ram():
    memory = MemoryStatus()
    memory.length = ctypes.sizeof(memory)
    if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(memory)):
        return memory.available_phys // MIB
    return None


def sample_memory(process):
    sample = {"ram_free_mib": available_ram()}
    memory = ProcessMemory()
    memory.size = ctypes.sizeof(memory)
    if ctypes.windll.psapi.GetProcessMemoryInfo(
        wt.HANDLE(int(process._handle)), ctypes.byref(memory), memory.size
    ):
        sample.update(rss_mib=memory.working // MIB, private_mib=memory.private // MIB)
    try:
        result = subprocess.run(
            ["nvidia-smi", "--query-gpu=memory.used,memory.free,utilization.gpu",
             "--format=csv,noheader,nounits", "-i", "0"],
            capture_output=True, text=True, timeout=4, creationflags=subprocess.CREATE_NO_WINDOW,
        )
        used, free, util = [int(x.strip()) for x in result.stdout.strip().split(",")]
        sample.update(gpu_used_mib=used, gpu_free_mib=free, gpu_util_pct=util)
    except (OSError, ValueError, subprocess.TimeoutExpired):
        pass
    return sample


def stats(samples):
    schema = {"ram_free_mib": min, "rss_mib": max, "private_mib": max,
              "gpu_used_mib": max, "gpu_free_mib": min, "gpu_util_pct": max}
    result = {"samples": len(samples)}
    for field, stat in schema.items():
        values = [row[field] for row in samples if field in row and row[field] is not None]
        result[field] = stat(values) if values else None
    return result


def json_write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")


class Server:
    def __init__(self, model, backend, destination, startup_log=False):
        self.model, self.backend = model, backend
        self.destination = destination
        self.startup_log = startup_log
        self.samples = []
        self.evidence = []
        self.done = threading.Event()
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            self.port = probe.getsockname()[1]

    def __enter__(self):
        gpu = self.backend == "gpu"
        weights = LOCAL / "models" / MODELS[self.model][2]
        self.args = [str(SERVER), "--offline", "-m", str(weights), "--host", "127.0.0.1",
                     "--port", str(self.port), "--no-webui", "--no-slots", "--jinja",
                     "--reasoning", "off", "--fit", "off", "--no-context-shift", "-c", str(CONTEXT),
                     "-np", str(PARALLEL), "--device", "Vulkan0" if gpu else "none",
                     "-ngl", "all" if gpu else "0", "-fa", "off"]
        if self.startup_log:
            self.args += ["--log-verbosity", "4", "--log-file",
                          str(self.destination / f"{self.model}-{self.backend}-startup.log")]
        self.start = time.perf_counter()
        self.base_ram = available_ram()
        if not gpu:
            # Reserve the mapped weights, 1 GiB for the system, and 1 GiB for inference buffers.
            minimum = (weights.stat().st_size + MIB - 1) // MIB + 2048
            if self.base_ram is None or self.base_ram < minimum:
                raise RuntimeError(f"CPU 추론에 필요한 가용 RAM {minimum} MiB, 현재 {self.base_ram} MiB")
        self.process = subprocess.Popen(self.args, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                        stderr=subprocess.STDOUT, text=True, encoding="utf-8",
                                        errors="replace", creationflags=subprocess.CREATE_NO_WINDOW)
        self.log_thread = threading.Thread(target=self.capture_log, daemon=True)
        self.monitor_thread = threading.Thread(target=self.monitor, daemon=True)
        self.log_thread.start()
        self.monitor_thread.start()
        self.load_s = None
        return self

    def capture_log(self):
        # Retain technical evidence only. The server is never asked to log input messages.
        allowed = re.compile(
            r"offload(?:ed|ing)|buffer size|Vulkan0|ggml_vulkan.*(?:GTX|found)|"
            r"error (?:loading|while loading)|failed to (?:load|allocate)|"
            r"llama_kv_cache:|server is listening|n_ctx_per_seq|chat template|"
            r"GPU device.*does not|ErrorOutOfDeviceMemory|GGML_ASSERT|grammar.*(?:failed|accepted)", re.I
        )
        for line in self.process.stdout:
            line = line.rstrip()
            if len(self.evidence) < 250 and len(line) < 400 and allowed.search(line):
                self.evidence.append(line)

    def monitor(self):
        while not self.done.is_set():
            sample = sample_memory(self.process)
            sample["time"] = time.perf_counter()
            self.samples.append(sample)
            if self.backend == "cpu" and (sample.get("ram_free_mib") or 0) < 1024:
                if self.process.poll() is None:
                    self.process.terminate()
                return
            self.done.wait(.75)

    def call(self, endpoint, payload=None, timeout=120):
        if self.process.poll() is not None:
            raise RuntimeError(f"runtime exit {self.process.returncode}")
        request = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/{endpoint}",
            None if payload is None else json.dumps(payload, ensure_ascii=False).encode("utf-8"),
            {"Content-Type": "application/json"},
        )
        with self.opener.open(request, timeout=timeout) as response:
            return json.load(response)

    def ready(self):
        deadline = self.start + 150
        while time.perf_counter() < deadline:
            try:
                if self.call("health", timeout=2).get("status") == "ok":
                    self.load_s = time.perf_counter() - self.start
                    return
            except (urllib.error.URLError, TimeoutError):
                pass
            time.sleep(.35)
        raise TimeoutError("model load timeout")

    def __exit__(self, *_):
        self.done.set()
        if self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=8)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait(timeout=4)
        self.monitor_thread.join(timeout=6)
        self.log_thread.join(timeout=4)
        json_write(self.destination / f"{self.model}-{self.backend}-runtime.json",
                   {"args": self.args, "load_s": self.load_s, "starting_ram_free_mib": self.base_ram,
                    "resources": stats(self.samples), "technical_log": self.evidence})

    def formatted_count(self, job):
        payload = {"messages": job["messages"], "add_generation_prompt": True,
                   "chat_template_kwargs": {"enable_thinking": False}}
        formatted = self.call("apply-template", payload, timeout=20)["prompt"]
        response = self.call("tokenize", {"content": formatted, "add_special": True,
                                         "parse_special": True}, timeout=20)
        return len(response["tokens"])

    def infer(self, job, budget, expected_tokens):
        start = time.perf_counter()
        row = {"case": job["case"], "framed_tokens": expected_tokens, "budget": budget}
        payload = dict(GENERATION, messages=job["messages"], max_tokens=budget,
                       chat_template_kwargs={"enable_thinking": False})
        if job.get("schema"):
            payload["response_format"] = {"type": "json_schema", "json_schema": {
                "name": "packing", "strict": True, "schema": job["schema"],
            }}
        try:
            result = self.call("v1/chat/completions", payload)
            choice = result["choices"][0]
            message = choice["message"]
            row.update(error=None, finish=choice.get("finish_reason"),
                       output=message.get("content") or "",
                       reasoning_present=bool(message.get("reasoning_content")),
                       usage=result.get("usage", {}), timings=result.get("timings", {}))
        except (OSError, ValueError, RuntimeError, KeyError, IndexError) as exc:
            row.update(error=error_kind(exc), finish=None, output="", usage={}, timings={})
        stop = time.perf_counter()
        row["elapsed_s"] = stop - start
        row["resources"] = stats([x for x in self.samples if start <= x["time"] <= stop])
        return row


def error_kind(exc):
    if isinstance(exc, urllib.error.HTTPError):
        return f"HTTP {exc.code}"
    if isinstance(exc, TimeoutError) or (
        isinstance(exc, urllib.error.URLError) and isinstance(exc.reason, TimeoutError)
    ):
        return "timeout"
    if isinstance(exc, RuntimeError) and str(exc).startswith("runtime exit"):
        return str(exc)
    return type(exc).__name__


def check_model(model):
    repo, revision, name, size, sha = MODELS[model]
    p = LOCAL / "models" / name
    with p.open("rb") as stream:
        assert stream.read(4) == b"GGUF"
        stream.seek(0)
        assert p.stat().st_size == size and hashlib.file_digest(stream, "sha256").hexdigest() == sha
    return {"repo": repo, "revision": revision, "file": name, "bytes": size,
            "sha256": sha, "license": "Apache-2.0"}


def run_model(model, backend, jobs, result_folder):
    rows = []
    path = result_folder / f"{model}-{backend}-requests.jsonl"
    with path.open("x", encoding="utf-8") as output, Server(model, backend, result_folder) as server:
        try:
            server.ready()
            print(f"{model} {backend} ready {server.load_s:.2f}s", flush=True)
        except (OSError, ValueError, RuntimeError) as exc:
            fail = error_kind(exc)
            for job in jobs:
                output.write(json.dumps(dict(case=job["case"], error=fail, output="", finish=None)) + "\n")
            print(f"{model} {backend} load failed {fail}", flush=True)
            return
        for job in jobs:
            budget = OUTPUT if job["case"] != "smoke" else 32
            try:
                count = server.formatted_count(job)
                if count + budget + 1 > CONTEXT:
                    row = dict(case=job["case"], error="context_budget", finish=None, output="",
                               framed_tokens=count, budget=budget)
                else:
                    row = server.infer(job, budget, count)
            except (OSError, ValueError, RuntimeError, KeyError) as exc:
                row = dict(case=job["case"], error=error_kind(exc), finish=None, output="")
            output.write(json.dumps(row, ensure_ascii=False) + "\n")
            output.flush()
            print(model, backend, row["case"], row.get("finish"), row.get("error"),
                  round(row.get("elapsed_s", 0), 2), flush=True)
            rows.append(row)
    return rows


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--prepare", action="store_true")
    parser.add_argument("--load-only", action="store_true")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--model", choices=MODELS)
    parser.add_argument("--backend", choices=("gpu", "cpu"))
    args = parser.parse_args()
    data, funcs, jobs, cases = freeze_inputs()
    if args.prepare:
        for j in jobs:
            assert set(j) == {"case", "messages", "schema"}
        print(f"frozen development corpus: {len(data['catalog'])} items, {len(jobs)} jobs")
        return
    assert args.output and args.model and args.backend
    out = args.output.resolve()
    assert out.is_relative_to(LOCAL) and out.is_dir()
    model = args.model
    metadata = check_model(model)
    metadata.update(design="existing split_name extended to all frozen development cases", context=CONTEXT,
                    generation=GENERATION, output_budget=OUTPUT, frozen_input_sha256=FROZEN_SHA,
                    case_sha256={j["case"]: hashlib.sha256(
                        json.dumps(j, ensure_ascii=False, sort_keys=True).encode()).hexdigest() for j in jobs})
    manifest = out / f"{model}-manifest.json"
    if manifest.exists():
        assert json.loads(manifest.read_text(encoding="utf-8")) == metadata
    else:
        json_write(manifest, metadata)
    if args.load_only:
        with Server(model, args.backend, out, startup_log=True) as server:
            server.ready()
            print(f"{model} {args.backend} startup log probe ready {server.load_s:.2f}s", flush=True)
        return
    smoke = dict(case="smoke", messages=[dict(role="user", content='다음 JSON 객체를 출력하세요. {"ok":true}')],
                 schema={"type": "object", "properties": {"ok": {"type": "boolean"}},
                         "required": ["ok"], "additionalProperties": False})
    run_model(model, args.backend, [smoke, *jobs] if args.backend == "gpu" else [smoke], out)


if __name__ == "__main__":
    main()
