"""Freeze ground truth first and compare retrieval/query variants on development only."""
import json
import statistics
import time
from datetime import datetime
from pathlib import Path

from app.llm.local_runtime import GemmaSession
from app.recommender import Recommender
from app.retrieval import GuideIndex, generate_query, raw_query
from evaluation.stage4.benchmark import save
from validation.check import read

DIR=Path("evaluation/stage5")
ARMS=[(query,method) for query in ("raw","llm","combined") for method in ("keyword","tfidf")]


def rank(trip,index,query):
    results={}
    for label,method in ARMS:
        started=time.perf_counter()
        values=raw_query(trip) if label=="raw" else query["terms"]
        if label=="combined" and query["origin"]=="llm":
            values=list(dict.fromkeys([*raw_query(trip),*values]))
        hits=index.search(values,method=method)
        results[f"{label}_{method}"]=dict(ids=[h["doc_id"] for h in hits],
                                         elapsed_s=time.perf_counter()-started)
    return results


def metrics(scored):
    overlap=[len(set(target)&set(hit["ids"])) for target,hit in scored]
    return dict(recall_at_3=statistics.mean(ok/len(target) for ok,(target,_) in zip(overlap,scored)),
                micro_recall=sum(overlap)/sum(len(target) for target,_ in scored),
                any_hit=sum(bool(n) for n in overlap), count=len(scored),
                precision_at_3=statistics.mean(ok/3 for ok in overlap),
                mrr=statistics.mean(next((1/i for i,k in enumerate(hit["ids"],1) if k in target),0)
                                    for target,hit in scored),
                duplicate=sum(len(hit["ids"])-len(set(hit["ids"])) for _,hit in scored),
                median_ms=statistics.median(hit["elapsed_s"]*1000 for _,hit in scored))


def main():
    import argparse
    parser=argparse.ArgumentParser()
    parser.add_argument("name")
    args=parser.parse_args()
    if not args.name.isascii() or not args.name.replace("-","").isalnum():
        parser.error("Invalid run name")
    out=DIR/args.name
    out.mkdir(exist_ok=True)
    log=out/"queries.jsonl"
    gold=read("evaluation/stage5/document_gold.json")["cases"]
    engine=Recommender()
    index=GuideIndex()
    cases={r["scenario_id"]:engine.checked_trip(r["trip"]) for r in read("evaluation/dev/scenarios.json")}
    assert len(cases)==10 and cases.keys()==gold.keys() and all(set(docs)<=index.terms.keys() for docs in gold.values())
    saved={r["case"]:r for line in log.read_text(encoding="utf-8").splitlines() if (r:=json.loads(line))} if log.exists() else {}
    if saved.keys()!=cases.keys():
        runtime=out/datetime.now().strftime("runtime-%H%M%S-%f")
        runtime.mkdir()
        with log.open("a",encoding="utf-8") as stream, GemmaSession(runtime) as server:
            for case,trip in cases.items():
                if case in saved:
                    continue
                query=generate_query(trip,server)
                row=dict(case=case,query=query,search=rank(trip,index,query))
                stream.write(json.dumps(row,ensure_ascii=False)+"\n")
                stream.flush()
                saved[case]=row
                print(case,query["origin"],row["search"]["combined_keyword"]["ids"],flush=True)
    arms={a:metrics([(gold[k],r["search"][a]) for k,r in saved.items()]) for a in next(iter(saved.values()))["search"]}
    save(out/"summary.json",dict(arms=arms,docs=len(index.guides),chunks=len(index.guides),
         llm_success=sum(r["query"]["origin"]=="llm" for r in saved.values()),
         llm_median_s=statistics.median(r["query"]["elapsed_s"] for r in saved.values())))
    print(json.dumps(arms))


if __name__=="__main__":
    main()

