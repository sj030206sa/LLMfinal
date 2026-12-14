"""Frozen A/B/C protocol for local, synthetic, pre-authorized cases only."""
import argparse
import hashlib
import json
import statistics
import sys
import time
import threading
import subprocess
from pathlib import Path

from app.llm.local_runtime import ROOT, GemmaSession
from app.pipeline import TravelPacking
from app.recommender import Recommender

sys.path.insert(0,str(ROOT / ".local"))
from score_local_eval import concept_score
from run_local_eval import available_ram

class EvaluationSession(GemmaSession):
    def __enter__(self):
        ram = available_ram()
        if ram is None or ram < 4096:
            raise RuntimeError("가용 RAM 4 GiB 미만 또는 확인 불가")
        vram = int(subprocess.check_output(["nvidia-smi","--query-gpu=memory.free","--format=csv,noheader,nounits","-i","0"],text=True,timeout=6).strip())
        if vram < 5120:
            raise RuntimeError("가용 VRAM 5 GiB 미만")
        return super().__enter__()

    def monitor(self):
        def protect():
            while not self.done.wait(0.35):
                if (available_ram() or 0) < 1024:
                    if self.process.poll() is None:
                        self.process.terminate()
                    return
        worker=threading.Thread(target=protect,daemon=True)
        worker.start()
        super().monitor()



def load(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_once(path, value):
    tmp=path.with_suffix(".partial")
    with tmp.open("w",encoding="utf-8") as out:
        json.dump(value,out,ensure_ascii=False,indent=2)
    tmp.replace(path)


def metrics(result,gold,criteria):
    items={i["id"]:i for i in result["items"]}
    counts=concept_score(gold,items)
    eligible=result["mode"]=="A" or result["eligible"]
    hits=result.get("retrieval",{}).get("hits",[])
    docs={h["doc_id"] for h in hits[:3]}
    relevant=set(criteria["documents"])
    evidence=[i["evidence"] for i in items.values() if i.get("evidence")]
    def matches(check):
        if check["type"]=="present":return check["id"] in items
        if check["type"]=="absent":return check["id"] not in (set(items)|set(result["raw_ids"]))
        if check["type"]=="pending":return any(i["name"] in check["names"] for i in result["pending"])
        if check["type"]=="clarify":return bool(result["validation"].get("ask"))
        if check["type"]=="quantity":
            v=items.get(check["id"],{}).get("quantity")
            return type(v) is int and check["min"]<=v<=check["max"]
        raise ValueError("Unknown frozen criterion")
    ranges=gold["quantity_ranges"]
    return dict(precision=counts["p"],recall=counts["r"],fixed_f1=(counts["f1"] or 0) if eligible else 0,
                required_missing=sorted(set(gold["required"])-items.keys()),unlisted=counts["unlisted"],
                quantity=[sum(matches(dict(type="quantity",id=i,min=lo,max=hi)) for i,(lo,hi) in ranges.items()),len(ranges)],
                criteria=[dict(label=c["label"],passed=eligible and matches(c)) for c in criteria["checks"]],
                json=result["json_ok"] if result["mode"]!="A" else None,
                schema=result["schema_ok"] if result["mode"]!="A" else None,
                top3_recall=len(docs&relevant)/len(relevant) if relevant and result["mode"]=="C" else None,
                top3_precision=len(docs&relevant)/3 if result["mode"]=="C" else None,
                citations=[dict(document=e["doc_id"],origin=e["origin"],found=any(e["doc_id"]==h["doc_id"] and e["chunk_id"]==h["chunk_id"] and bool(e.get("quote")) and e["quote"] in h["text"] for h in hits)) for e in evidence])


def main():
    parser=argparse.ArgumentParser()
    for name in ("cases","gold","criteria","output"):
        parser.add_argument("--"+name,type=Path,required=True)
    parser.add_argument("--approved-frozen-run",action="store_true",required=True)
    args=parser.parse_args()
    scenarios=load(args.cases)
    gold={v["scenario_id"]:v for v in load(args.gold)}
    criteria=load(args.criteria)
    ids=[v["scenario_id"] for v in scenarios]
    if len(ids)!=len(set(ids)) or set(ids)!=set(gold) or set(ids)!=set(criteria):
        raise ValueError("Cases, gold and frozen criteria must match")
    run=args.output
    run.mkdir(exist_ok=True,parents=True)
    key={name:digest(getattr(args,name)) for name in ("cases","gold","criteria")}
    key["software"]={p.relative_to(ROOT).as_posix():digest(p) for folder in ("app","data","config",".local","validation") for p in (sorted((ROOT/folder).glob("*.py")) if folder==".local" else sorted((ROOT/folder).rglob("*"))) if p.is_file() and p.suffix in (".py",".json",".sql") and (folder!="evaluation" or p.suffix==".py")}
    key["evaluator"]=digest(Path(__file__))
    frozen=run/"manifest.json"
    if frozen.exists() and load(frozen)!=key:raise RuntimeError("Inputs or system changed")
    if not frozen.exists():write_once(frozen,key)
    for index,row in enumerate(scenarios):
        case=row["scenario_id"]
        for mode in "ABC":
            out=run/f"{index:03d}-{mode}.json"
            if out.exists():continue
            begin=time.monotonic()
            rec=dict(case=case,mode=mode)
            try:
                if mode=="A":result=Recommender(None).recommend(row["trip"],mode="A")
                else:
                    runtime=run/f"runtime-{index}-{mode}-{time.time_ns()}"
                    runtime.mkdir()
                    with EvaluationSession(runtime) as session:
                        if mode=="B":result=Recommender(session).recommend(row["trip"],mode="B")
                        else:result=TravelPacking(session).recommend(row["trip"])
                    rec["load_s"]=session.load_s
                rec.update(result=result,metrics=metrics(result,gold[case],criteria[case]),processing_s=result["elapsed_s"])
            except (ValueError,RuntimeError,OSError,KeyError,AssertionError,subprocess.SubprocessError) as exc:
                rec.update(error=type(exc).__name__,metrics=dict(fixed_f1=0))
            rec["total_s"]=time.monotonic()-begin
            write_once(out,rec)
            if "error" in rec:
                raise RuntimeError(f"Recorded failure at case {index} arm {mode}; inspect before resuming")
    values=[load(p) for p in sorted(run.glob("[0-9]*-[ABC].json"))]
    write_once(run/"summary.json",{m:{"n":len(ids),"fixed_macro_f1":statistics.mean(v["metrics"]["fixed_f1"] for v in values if v["mode"]==m),"failures":sum("error" in v or v.get("result",{}).get("status")=="fallback" for v in values if v["mode"]==m)} for m in "ABC"})


if __name__=="__main__":
    main()

