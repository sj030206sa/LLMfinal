"""Compare A/B from the Stage 4 run with genuine retrieval on identical dev inputs."""
import argparse
import hashlib
import json
from datetime import datetime
from pathlib import Path

from app.llm.local_runtime import CONTEXT, GENERATION, GemmaSession
from app.pipeline import TravelPacking
from evaluation.stage4.benchmark import aggregate, save, score
from validation.check import read

ROOT=Path("evaluation/stage6")
STAGE4=Path("evaluation/stage4/gemma-dev/requests.jsonl")
STAGE5=Path("evaluation/stage5/gemma-dev/queries.jsonl")


def load(path):
    return {r["case"]:r for line in path.read_text(encoding="utf-8").splitlines() if (r:=json.loads(line))}


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("name")
    args=parser.parse_args()
    if not args.name.isascii() or not args.name.replace("-","").isalnum():
        parser.error("Invalid run name")
    output=ROOT/args.name
    output.mkdir(exist_ok=True)
    dev={r["scenario_id"]:r["trip"] for r in read("evaluation/dev/scenarios.json")}
    gold={r["scenario_id"]:r for r in read("evaluation/dev/gold.draft.json")}
    base,queries=load(STAGE4),load(STAGE5)
    assert len(dev)==10 and dev.keys()==gold.keys()==base.keys()==queries.keys()
    assert all(base[k]["results"]["B"]["trip"]==trip for k,trip in dev.items())
    settings=output/"inputs.json"
    files=[STAGE4,STAGE5,Path("data/travel_guides.json"),Path("data/catalog.json"),
           Path("evaluation/dev/scenarios.json"),Path("evaluation/dev/gold.draft.json"),
           Path("app/llm/recommendation_contract.py"),Path("app/recommender.py"),
           Path("app/pipeline.py"),Path("app/retrieval.py")]
    hashes={str(f):hashlib.sha256(f.read_bytes()).hexdigest() for f in files}
    if settings.exists():
        if json.loads(settings.read_text(encoding="utf-8"))["sha256"]!=hashes:
            raise ValueError("Run inputs changed")
    else:
        save(settings,dict(sha256=hashes,model="gemma",context=CONTEXT,generation=GENERATION,
                           query="reused measured Stage 5 query for identical input"))
    log=output/"requests.jsonl"
    saved=load(log) if log.exists() else {}
    if saved.keys()!=dev.keys():
        runtime=output/datetime.now().strftime("runtime-%H%M%S-%f")
        runtime.mkdir()
        with log.open("a",encoding="utf-8") as stream, GemmaSession(runtime) as session:
            service=TravelPacking(session)
            for case,travel in dev.items():
                if case in saved:
                    continue
                result=service.with_query(travel,cached_query=queries[case]["query"])
                row=dict(case=case,result=result,metrics=score(gold[case],result,service.engine))
                stream.write(json.dumps(row,ensure_ascii=False)+"\n")
                stream.flush()
                saved[case]=row
                print(case,row["metrics"]["fixed_f1"],row["metrics"]["special"],
                      row["metrics"]["schema"],row["metrics"]["verified"],flush=True)
    result={m:aggregate([row["metrics"][m] for row in base.values()]) for m in ("A","B")}
    result["C"]=aggregate([row["metrics"] for row in saved.values()])
    item_citations=[i["evidence"] for row in saved.values() for i in row["result"]["items"] if i["evidence"]]
    result["evidence"]=dict(confirmed=len(item_citations),
                            llm=sum(e["origin"]=="llm" for e in item_citations),
                            python=sum(e["origin"]=="python_verified" for e in item_citations),
                            passed_document_checks=len(item_citations),
                            no_search=sum(r["result"]["retrieval"]["status"]=="no_hits" for r in saved.values()))
    result["token_counts"]={k:{m:(base[k]["metrics"][m]["usage"] if m=="B" else r["metrics"]["usage"])
                                for m in ("B","C")} for k,r in saved.items()}
    save(output/"summary.json",result)
    print(json.dumps({k:r for k,r in result.items() if k!="token_counts"}))


if __name__=="__main__":
    main()

