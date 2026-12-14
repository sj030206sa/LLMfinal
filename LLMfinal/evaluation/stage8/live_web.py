"""Verify the real web HTTP workflow with synthetic data and the local GPU."""
import argparse
import hashlib
import http.client
import json
import statistics
import threading
import time
from contextlib import contextmanager
from pathlib import Path

from app import web_server
from evaluation.stage4.benchmark import save
from validation.check import read


@contextmanager
def active(app):
    server=web_server.LocalServer(app,0)
    thread=threading.Thread(target=server.serve_forever)
    thread.start()
    try:
        yield server.server_port
    finally:
        server.shutdown()
        thread.join()
        server.server_close()
        app.close()


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("name")
    args=parser.parse_args()
    if not args.name.isascii() or not args.name.replace("-","").isalnum():
        parser.error("Invalid run name")
    output=Path("evaluation/stage8")/args.name
    output.mkdir()
    log=(output/"raw-model.jsonl").open("x",encoding="utf-8")

    class AuditedSession(web_server.InteractiveGemmaSession):
        def generate(self,*args):
            result=super().generate(*args)
            log.write(json.dumps(result,ensure_ascii=False)+"\n")
            log.flush()
            return result

    web_server.InteractiveGemmaSession=AuditedSession
    database=output/"synthetic.sqlite3"
    measured={}
    log_steps=(output/"http.jsonl").open("x",encoding="utf-8")

    def request(port,name,path,body=None,headers=None,wanted=200):
        conn=http.client.HTTPConnection("127.0.0.1",port,timeout=120)
        supplied={"X-Packing-Client":"local","Content-Type":"application/json"}
        supplied.update(headers or {})
        data=None if body is None else json.dumps(body,ensure_ascii=False).encode("utf-8")
        started=time.perf_counter()
        try:
            conn.request("GET" if body is None else "POST",path,data,supplied)
            reply=conn.getresponse()
            content=reply.read().decode("utf-8-sig")
        finally:
            conn.close()
        info=dict(status=reply.status,seconds=time.perf_counter()-started)
        measured[name]=info
        log_steps.write(json.dumps(dict(step=name,**info))+"\n")
        log_steps.flush()
        print(name,reply.status,round(info["seconds"],2),flush=True)
        result=json.loads(content) if "application/json" in reply.getheader("Content-Type","") else content
        assert reply.status==wanted,(name,result)
        return result

    with log,log_steps,active(web_server.WebService(database,output/"runtime")) as port:
        assert "여행 계획" in request(port,"page","/")
        assert "const view" in request(port,"script","/app.js")
        assert ".summary" in request(port,"styles","/styles.css")
        performance=request(port,"performance","/api/performance")
        assert performance["split"]=="개발 사례 10건" and round(performance["modes"]["C"]["fixed_f1"],3)==0.847
        request(port,"host","/api/trips",headers={"Host":"other.invalid"},wanted=403)
        request(port,"cross_site","/api/new",{},headers={"Origin":"http://other.invalid"},wanted=403)
        request(port,"mutation_header","/api/new",{},headers={"X-Packing-Client":""},wanted=403)
        request(port,"path","/%2e%2e/data/catalog.json",wanted=404)
        request(port,"body_limit","/api/new",{"profile":"x"*21_000},wanted=400)
        assert request(port,"empty_trips","/api/trips")["trips"]==[]
        profile=dict(region="가상 설원",country="대한민국",scope="국내",days=4,nights=3,season="겨울",
                     people=1,purposes=["관광"],activities=["사진촬영"],baggage="혼합",laundry="불가",
                     special="눈밭에서 개인 카메라로 촬영해요. 삼각대는 빌려요.")
        state=request(port,"recommend","/api/new",{"profile":profile})["state"]
        assert state["recommendation_status"]=="ok"
        assert any(x["evidence"] for x in state["items"]) and "IT0098" not in {i["id"] for i in state["items"]}
        trip_id=state["profile"]["trip_id"]
        save(output/"trip.json",{"id":trip_id})

        def submit(name,path,values,wanted=200):
            return request(port,name,path,dict(id=trip_id,revision=state["revision"])|values,wanted=wanted)

        def item(key):
            return next(x for x in state["items"] if x["id"]==key)

        state=submit("check","/api/packed",{"item":"IT0002","quantity":1})["state"]
        assert item("IT0002")["complete"]
        state=submit("uncheck","/api/packed",{"item":"IT0002","quantity":0})["state"]
        assert not item("IT0002")["complete"]
        state=submit("quantity","/api/packed",{"item":"IT0015","quantity":4})["state"]
        assert item("IT0015")["shortage"]==0
        submit("invalid_quantity","/api/packed",{"item":"IT0015","quantity":-1},400)
        submit("stale_revision","/api/packed",{"item":"IT0015","quantity":1,"revision":0},409)
        state=submit("scan","/api/scan",{})["state"]
        assert not ({i["id"] for i in state["candidates"]}&{i["id"] for i in state["items"]})
        assert not ({"IT0098","IT0033"}&{i["id"] for i in state["candidates"]})
        for name,text,field,value in [
            ("duration","여행 기간을 4일에서 6일로 늘려줘.","days",6),
            ("activity","등산도 할 예정이야.","activities",["사진촬영","등산"]),
            ("baggage","위탁 없이 기내 수하물만 가져갈게.","baggage","기내"),
        ]:
            response=submit(name,"/api/turn",{"text":text})
            assert response["status"]=="applied",(name,response.get("question"))
            state=response["state"]
            assert state["profile"][field]==value and item("IT0015")["packed"]==4
        assert item("IT0015")["quantity"]==6 and item("IT0015")["shortage"]==2
        for name,text in [("ambiguous","며칠 더 머물 거야."),("unsupported","준비물을 다 지워줘.")]:
            response=submit(name,"/api/turn",{"text":text})
            assert response["status"]=="held" and response["state"]==state
        submit("invalid_duration","/api/edit",{"profile":profile|{"days":0}},400)
        assert request(port,"refresh","/api/state?id="+trip_id)["state"]==state

    with active(web_server.WebService(database,output/"unused",False)) as port:
        assert request(port,"restarted","/api/state?id="+trip_id)["state"]==state
        assert len(request(port,"saved_list","/api/trips")["trips"])==1
    telem=read(str((output/"runtime/gemma-gpu-runtime.json").resolve()))
    preserved=read("evaluation/stage7/frozen.json")["preexisting"]
    assert all(hashlib.sha256(Path(p).read_bytes()).hexdigest()==dig for p,dig in preserved.items())
    stats=telem["resources"]
    assert stats["ram_free_mib"]>=1024
    generated=[json.loads(line) for line in (output/"raw-model.jsonl").read_text(encoding="utf-8").splitlines()]
    save(output/"summary.json",dict(http=measured,operations=len(measured),final_state=state,
         resources=stats,load_s=telem["load_s"],protected=len(preserved),actual_calls=len(generated),
         clipped=sum(r.get("finish")=="length" for r in generated),
         packing_median_s=statistics.median(measured[p]["seconds"] for p in ("check","uncheck","quantity"))))
    print("Verified real HTTP workflows, restart and protected hashes.")


if __name__=="__main__":
    main()

