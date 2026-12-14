"""Run final command-only GPU validation with the same frozen sequence."""
import json
import statistics
from pathlib import Path

from app.llm.local_runtime import GemmaSession
from app.multiturn import change,interpret
from evaluation.stage4.benchmark import save
from evaluation.stage7.benchmark import profile
from validation.check import read


def main():
    root=Path("evaluation/stage7/gemma-dev-final-commands")
    root.mkdir()
    cases=read("evaluation/stage7/frozen.json")["turns"]
    state=dict(profile=profile("synthetic-turn"),recent=[])
    rows=[]
    with (root/"raw.jsonl").open("x",encoding="utf-8") as stream, GemmaSession(root) as gpu:
        for _,text,expected,updates in cases:
            interpreted=interpret(gpu,state,text)
            command=interpreted["command"]
            args=[command[k] for k in ("target","operation","number","value")] if command else None
            previous=state["profile"]
            try:
                proposed=change(previous,command,text)
            except ValueError as exc:
                proposed=previous
                question=str(exc)
            else:
                question=""
            verdict=dict(actual=args,expected=expected,intent=bool(args and args[0]==expected[0]),
                         exact=args==expected,simulated_correct=proposed==previous|updates,
                         unauthorized=not updates and proposed!=previous,held=bool(question),
                         response=interpreted,question=question)
            rows.append(verdict)
            if previous!=proposed:
                changes={k:[previous[k],v] for k,v in proposed.items() if previous[k]!=v}
                state=dict(profile=proposed,recent=[*state["recent"][-2:],{"origin":"llm","conditions":changes}])
            stream.write(json.dumps(verdict,ensure_ascii=False)+"\n")
            stream.flush()
            print(len(rows),args,verdict["simulated_correct"],flush=True)
    summary={k:sum(x[k] for x in rows) for k in ("intent","exact","simulated_correct","unauthorized","held")}
    summary.update(schema=sum(x["actual"] is not None for x in rows),count=len(rows),
                   median_s=statistics.median(x["response"]["elapsed_s"] for x in rows),
                   previous_label=rows[1]["response"]["command"]["reference"] if rows[1]["actual"] else None,
                   context_state=rows[1]["simulated_correct"],
                   clarify_raw=sum(x["intent"] for x in rows if x["expected"][0]=="clarify"),
                   clarify_held=sum(x["held"] for x in rows if x["expected"][0]=="clarify"))
    save(root/"summary.json",summary)
    print(summary)


if __name__=="__main__":
    main()

