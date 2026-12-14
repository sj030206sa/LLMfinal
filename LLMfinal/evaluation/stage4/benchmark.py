"""Development-only scorer and resumable real local evaluation."""
import argparse
import json
import statistics
from datetime import datetime
from pathlib import Path

from app.llm.local_runtime import CONTEXT, GENERATION, GemmaSession, ROOT
from app.recommender import Recommender
from score_local_eval import average, concept_score, p95
from validation.check import read


def special_checks(case, items, result, swimming):
    keys = items.keys()
    checks = {
        "D01": ("IT0041",), "D02": ("IT0041",), "D04": ("IT0088", "IT0194"),
        "D06": ("IT0202",), "D07": ("IT0181",),
    }
    if case in checks:
        return [set(checks[case]) <= keys]
    if case == "D03":
        return [items.get("IT0015", {}).get("quantity") in (2, 3)]
    if case == "D05":
        return [key in keys for key in ("IT0095", "IT0030")]
    if case == "D08":
        return [any(row["name"] in {"본폴더", "접지 주걱"} and row["quantity"] == 1
                    for row in result["pending"])]
    if case == "D09":
        return [bool(result["validation"]["ask"]) and not swimming.intersection(keys)]
    if case == "D10":
        return [key in keys for key in ("IT0080", "IT0137")]
    raise ValueError("Unexpected development case")


def score(gold, result, engine):
    case = gold["scenario_id"]
    items = {item["id"]: item for item in result["items"]}
    quantities = gold["quantity_ranges"]
    swimming = {item["id"] for item in engine.rows if {"수영","야외수영"} & set(item["when"])}
    forbidden = set(gold["inappropriate"]) if gold["negative_checks"] else set()
    if case in ("D02", "D09"):
        forbidden |= swimming
    raw = result["raw_ids"]
    ranked = concept_score(gold, items)
    checks = special_checks(case, items, result, swimming)
    assert len(checks) == len(gold["special_checks"])
    req = result["raw"] or {}
    citations = result["validation"]["citations"]
    return dict(concepts=ranked, fixed_f1=(ranked["f1"] or 0) if result["mode"] == "A" or result["eligible"] else 0,
                missing_required=sorted(set(gold["required"])-items.keys()), special=[sum(checks),len(checks)],
                quantity=[sum(type(items.get(key,{}).get("quantity")) is int and low<=items[key]["quantity"]<=high
                              for key,(low,high) in quantities.items()),len(quantities)],
                negative=[int(bool(gold["negative_checks"]) and not bool(forbidden & (items.keys() | set(raw)))
                              and (result["mode"]=="A" or result["eligible"])),int(bool(gold["negative_checks"]))],
                raw_forbidden=sorted(forbidden & set(raw)), final_forbidden=sorted(forbidden & items.keys()),
                raw_duplicate=len(raw)-len(set(raw)), duplicate=len(result["items"])-len(items),
                invalid_id=len(items.keys()-engine.ids),
                invalid_quantity=sum(item["quantity"] is not None and item["quantity"]<=0 for item in items.values()),
                json=int(result["json_ok"]), schema=int(result["schema_ok"]), cut=int(req.get("finish")=="length"),
                pending=len(result["pending"]), extra=len(result["validation"]["extra"]),
                citations=len(citations), verified=sum(x["supported"] for x in citations),
                llm_citations=sum(x["supported"] and x.get("origin")=="llm" for x in citations),
                elapsed_s=result["elapsed_s"], usage=req.get("usage",{}), resources=req.get("resources",{}),
                error=req.get("error"), fallback=result["status"]=="fallback")


def aggregate(scores):
    counts=lambda k:[sum(s[k][i] for s in scores) for i in range(2)]
    times=[s["elapsed_s"] for s in scores]
    sums={k:sum(s[k] for s in scores) for k in (
        "raw_duplicate","duplicate","invalid_id","invalid_quantity","json","schema","cut",
        "pending","extra","citations","verified","llm_citations","fallback")}
    minimum=[s["resources"].get("ram_free_mib") for s in scores]
    maximum=[s["resources"].get("gpu_used_mib") for s in scores]
    return dict(count=len(scores), precision=average(s["concepts"]["p"] for s in scores),
                recall=average(s["concepts"]["r"] for s in scores),
                fixed_f1=statistics.mean(s["fixed_f1"] for s in scores),
                missing_required=sum(len(s["missing_required"]) for s in scores),
                unlisted=sum(len(s["concepts"]["unlisted"]) for s in scores),
                special=counts("special"),quantity=counts("quantity"),negative=counts("negative"),
                raw_forbidden=sum(len(s["raw_forbidden"]) for s in scores),
                final_forbidden=sum(len(s["final_forbidden"]) for s in scores),
                median_s=statistics.median(times),p95_s=p95(times),
                ram_free_mib=min((x for x in minimum if x is not None),default=None),
                vram_used_mib=max((x for x in maximum if x is not None),default=None),**sums)


def save(path, data):
    with path.open("x",encoding="utf-8") as stream:
        json.dump(data,stream,ensure_ascii=False,indent=2)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("directory",type=Path)
    args=parser.parse_args()
    dest=args.directory.resolve()
    if not dest.is_relative_to(ROOT/"evaluation/stage4") or dest==ROOT/"evaluation/stage4":
        parser.error("A run subdirectory under evaluation/stage4 is required")
    dest.mkdir(exist_ok=True)
    log=dest/"requests.jsonl"
    gold={x["scenario_id"]:x for x in read("evaluation/dev/gold.draft.json")}
    cases={x["scenario_id"]:x["trip"] for x in read("evaluation/dev/scenarios.json")}
    assert len(cases)==10 and gold.keys()==cases.keys()
    saved={r["case"]:r for line in log.read_text(encoding="utf-8").splitlines() if (r:=json.loads(line))} if log.exists() else {}
    if len(saved)<len(cases):
        run=dest/datetime.now().strftime("runtime-%H%M%S-%f")
        run.mkdir()
        with log.open("a",encoding="utf-8") as stream, GemmaSession(run) as server:
            save(run/"settings.json",dict(model=server.model_metadata,context=CONTEXT,generation=GENERATION))
            engine=Recommender(server)
            for case,trip in cases.items():
                if case in saved:
                    continue
                variants={m:engine.recommend(trip,mode=m) for m in ("A","B")}
                row=dict(case=case,results=variants,
                         metrics={m:score(gold[case],r,engine) for m,r in variants.items()})
                stream.write(json.dumps(row,ensure_ascii=False)+"\n")
                stream.flush()
                saved[case]=row
                print(case,row["metrics"]["B"]["fixed_f1"],row["metrics"]["B"]["schema"],flush=True)
    summary={m:aggregate([row["metrics"][m] for row in saved.values()]) for m in ("A","B")}
    save(dest/"summary.json",summary)
    print(json.dumps(summary))


if __name__ == "__main__":
    main()

