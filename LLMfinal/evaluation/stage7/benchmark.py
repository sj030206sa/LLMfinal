"""Frozen synthetic actual-GPU evaluation of turn and semantic scan behavior."""
import argparse
import json
import statistics
import time
import uuid
from pathlib import Path

from app.checklist import Checklist
from app.llm.local_runtime import CONTEXT, GENERATION, GemmaSession
from app.pipeline import TravelPacking
from app.trip_service import TripService
from evaluation.stage4.benchmark import save
from validation.check import read


def profile(key):
    return dict(trip_id=key,region="가상 지역",scope="국내",days=4,nights=3,season="가을",
                purposes=["관광"],activities=[],baggage="혼합",people=1,
                special="",laundry="불가",excluded_ids=[],user_items=[])


def native_probe(server):
    request=dict(GENERATION,messages=[
        {"role":"system","content":"여행 일정 명령을 알맞은 도구로 처리한다."},
        {"role":"user","content":"여행 기간을 6일로 설정해줘."}],
        max_tokens=220,chat_template_kwargs={"enable_thinking":False},
        tools=[{"type":"function","function":{"name":"set_duration","description":"여행 기간을 설정",
            "parameters":{"type":"object","properties":{"days":{"type":"integer"}},"required":["days"]}}}],
        tool_choice="auto")
    try:
        reply=server.call("v1/chat/completions",request)
        choice=reply["choices"][0]
        return dict(finish=choice.get("finish_reason"),message=choice.get("message"),executed=False)
    except (OSError,ValueError,RuntimeError,KeyError,IndexError) as e:
        return dict(error=type(e).__name__,executed=False)


def main():
    p=argparse.ArgumentParser()
    p.add_argument("name")
    p.add_argument("--reuse-scans",type=Path)
    opt=p.parse_args()
    if not opt.name.isascii() or not opt.name.replace("-","").isalnum():
        p.error("Invalid run name")
    out=Path("evaluation/stage7")/opt.name
    out.mkdir()
    frozen=read("evaluation/stage7/frozen.json")
    save(out/"run.json",dict(context=CONTEXT,generation=GENERATION,fixture="evaluation/stage7/frozen.json"))
    db=Checklist(out/"synthetic.sqlite3")
    ops,scans=[],[]
    previous={}
    if opt.reuse_scans:
        for line in opt.reuse_scans.read_text(encoding="utf-8").splitlines():
            row=json.loads(line)
            if row["kind"]=="scan":
                previous[row["case"]]=row
            if row["kind"]=="native_probe":
                previous["native"]=row["probe"]
    with GemmaSession(out) as session, (out/"raw.jsonl").open("x",encoding="utf-8") as stream:
        def record(data):
            stream.write(json.dumps(data,ensure_ascii=False)+"\n")
            stream.flush()

        service=TripService(db,TravelPacking(session))
        key="synthetic-turn"
        state=service.create(profile(key))
        state=db.packed(key,state["revision"],"IT0015",4)
        record(dict(kind="initial",state=state))
        for _,text,expected,updates in frozen["turns"]:
            before=state
            hit=service.turn(key,state["revision"],text)
            state=hit["state"]
            command=hit["interpretation"]["command"]
            actual=[command[k] for k in ("target","operation","number","value")] if command else None
            goal=before["profile"]|updates
            synchronized=state["profile"]==goal
            retained=next(i["packed"] for i in state["items"] if i["id"]=="IT0015")==4
            row=dict(kind="turn",text=text,expected=expected,actual=actual,hit=hit,
                     expected_updates=updates,intent=actual is not None and expected[0]==actual[0],
                     exact=actual==expected,state_correct=synchronized,retained=retained,
                     unauthorized=not updates and hit["status"]=="applied")
            ops.append(row)
            record(row)
            print("turn",len(ops),actual,hit["status"],synchronized,flush=True)
        for case,season,activities,text,current,expected,new,blocked in frozen["scans"]:
            if case in previous:
                scans.append(previous[case])
                record(previous[case])
                print(case,"reused",flush=True)
                continue
            complete=[*current,"IT0002","IT0015","IT0057","IT0058"]
            trip=profile(case)|dict(season=season,activities=activities,special=text)
            result=service.pipeline.recommend(trip,current_item_ids=complete)
            selected={x["id"] for x in result["semantic_gaps"]}
            targets=set(expected)
            proposed={x["name"] for x in result["pending"]}
            row=dict(kind="scan",case=case,result=result,expected=expected,found=sorted(selected),
                     tp=len(selected&targets),fp=len(selected-targets),fn=len(targets-selected),
                     forbidden=sorted(set(blocked)&selected),novel_expected=new,novel_found=sorted(proposed),
                     duplicate=sorted(selected&set(complete)),exact=targets==selected and proposed==set(new))
            scans.append(row)
            record(row)
            print(case,sorted(selected),sorted(proposed),row["exact"],flush=True)
        probe=previous.get("native") or native_probe(session)
        record(dict(kind="native_probe",probe=probe))
        print("native",bool(probe.get("message",{}).get("tool_calls")),flush=True)
    mean=lambda key:sum(bool(x[key]) for x in ops)
    times=[x["hit"]["elapsed_s"] for x in ops]
    tp,fp,fn=(sum(x[k] for x in scans) for k in ("tp","fp","fn"))
    data=dict(turn=dict(count=len(ops),intent=mean("intent"),exact=mean("exact"),
                        schema=sum(x["actual"] is not None for x in ops),state_correct=mean("state_correct"),
                        retained=mean("retained"),unauthorized=mean("unauthorized"),
                        explicit_context=ops[1]["hit"]["interpretation"]["command"]["reference"]=="previous" if ops[1]["actual"] else False,
                        clarify_good=sum(x["hit"]["status"]=="held" and x["intent"] for x in ops if x["expected"][0]=="clarify"),
                        clear_success=sum(x["state_correct"] for x in ops if x["expected_updates"]),
                        clear_count=sum(bool(x["expected_updates"]) for x in ops),
                        median_s=statistics.median(times),p95_s=statistics.quantiles(times,n=100,method="inclusive")[94]),
              omission=dict(count=len(scans),tp=tp,fp=fp,fn=fn,precision=tp/(tp+fp) if tp+fp else None,
                            recall=tp/(tp+fn),f1=2*tp/(2*tp+fp+fn),exact=sum(x["exact"] for x in scans),
                            disallowed=sum(len(x["forbidden"]) for x in scans),duplicate=sum(len(x["duplicate"]) for x in scans),
                            median_s=statistics.median(x["result"]["elapsed_s"] for x in scans)),
              native=probe)
    save(out/"summary.json",data)
    print(json.dumps(data,ensure_ascii=False),flush=True)


if __name__=="__main__":
    main()

