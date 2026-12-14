"""Loopback-only interface for the local packing service."""
import argparse
import json
import mimetypes
import msvcrt
import sqlite3
import threading
import uuid
from datetime import datetime, timezone
from contextlib import ExitStack, contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from app.checklist import Checklist, Conflict
from app.llm.local_runtime import CONTEXT, ROOT, GemmaSession, error_kind, strict_json
from app.pipeline import TravelPacking
from app.trip_service import TripService
from validation.check import read

ASSETS=ROOT/"app/web"
STATIC={"/":"index.html","/app.js":"app.js","/styles.css":"styles.css"}
MAX_BODY=20_000


class Busy(Conflict):
    pass


class InteractiveGemmaSession(GemmaSession):
    """Keep all input candidates and fit generation to measured remaining context."""
    def generate(self, request, budget, label):
        try:
            framed = self.formatted_count(request)
            room = CONTEXT - framed - 2
            if room < min(352,budget):
                return dict(case=label,error="context_budget",finish=None,output="",framed_tokens=framed)
            used = min(budget,room)
            result = self.infer(dict(request,case=label),used,framed)
            if used < budget:
                result["requested_budget"] = budget
            return result
        except (OSError,RuntimeError,ValueError,KeyError,IndexError) as exc:
            return dict(case=label,error=error_kind(exc),finish=None,output="")


@contextmanager
def model_lock(path):
    """Reserve this project's web model across processes."""
    with path.open("a+b") as handle:
        if handle.tell()==0:
            handle.write(b"0")
            handle.flush()
        handle.seek(0)
        try:
            msvcrt.locking(handle.fileno(),msvcrt.LK_NBLCK,1)
        except OSError as exc:
            raise Busy("다른 웹 프로세스에서 이미 로컬 모델을 사용 중이에요.") from exc
        try:
            yield
        finally:
            handle.seek(0)
            msvcrt.locking(handle.fileno(),msvcrt.LK_UNLCK,1)


class WebService:
    def __init__(self, path, runtime, use_model=True, backend="gpu"):
        self.backend=backend
        self.db=Checklist(path)
        self.runtime=runtime
        self.use_model=use_model
        self.lock=threading.Lock()
        self.stack=ExitStack()
        self.trip_service=None
        self.event_log=runtime.with_name(runtime.name+"-failures.jsonl")

    def record_failure(self, operation, code):
        event = {"at":datetime.now(timezone.utc).isoformat(),"operation":operation,"code":code}
        try:
            with self.event_log.open("a",encoding="utf-8") as stream:
                stream.write(json.dumps(event)+"\n")
        except OSError:
            # A diagnostic write should never replace the safe response to the client.
            return

    def close(self):
        with self.lock:
            self.stack.close()

    def service(self):
        if self.trip_service is None:
            session=None
            if self.use_model:
                runtime=self.runtime
                if runtime.exists():
                    runtime=runtime.with_name(runtime.name+"-retry-"+uuid.uuid4().hex)
                with ExitStack() as startup:
                    startup.enter_context(model_lock(ROOT/".local/web-model.lock"))
                    runtime.mkdir(parents=True,exist_ok=False)
                    try:
                        session=startup.enter_context(InteractiveGemmaSession(runtime, self.backend))
                    except (OSError,RuntimeError,ValueError) as exc:
                        self.record_failure("startup","timeout" if isinstance(exc,TimeoutError) else "runtime_error")
                        raise
                    self.stack.enter_context(startup.pop_all())
            self.trip_service=TripService(self.db,TravelPacking(session),self.record_failure)
        return self.trip_service

    def view(self, path, query):
        if path=="/api/trips":
            return {"trips":[{k:t.get(k) for k in ("trip_id","region","country","days")} for t in self.db.trips()]}
        if path=="/api/state":
            if not query.startswith("id=") or "&" in query:
                raise ValueError("여행 ID를 확인해주세요.")
            return {"state":self.db.get(check_id(query[3:]))}
        if path=="/api/performance":
            history=read("evaluation/stage6/gemma-dev/summary.json")
            search=read("evaluation/stage5/gemma-dev/summary.json")
            return dict(split="개발 사례 10건", model="Gemma 4 E4B IT QAT Q4_0",
                        method="키워드 · 구조화 원문과 Gemma 질의",
                        search=search["arms"]["combined_keyword"],docs=search["docs"],
                        evidence=history["evidence"], modes={m:history[m] for m in ("A","B","C")})
        raise KeyError("요청한 화면을 찾지 못했어요.")

    def mutate(self,path,body):
        if path not in {"/api/customize","/api/new","/api/edit","/api/packed","/api/scan","/api/confirm","/api/turn"}:
            raise KeyError("요청한 작업을 찾지 못했어요.")
        if not isinstance(body,dict):
            raise ValueError("입력 형식이 올바르지 않아요.")
        if not self.lock.acquire(blocking=False):
            raise Busy("다른 작업을 처리 중이에요. 잠시 후 시도해주세요.")
        try:
            if path=="/api/new":
                profile=bounded_profile(body.get("profile"))
                profile["trip_id"]=uuid.uuid4().hex
                return {"state":self.service().create(profile)}
            key=check_id(body.get("id"))
            rev=body.get("revision")
            if type(rev) is not int or rev<0:
                raise ValueError("여행 상태를 다시 불러와주세요.")
            if path=="/api/customize":
                return {"state":self.db.customize(key,rev,body.get("action"),body.get("item"),body.get("name"),body.get("quantity"))}
            if path=="/api/packed":
                return {"state":self.db.packed(key,rev,body.get("item"),body.get("quantity"))}
            if path=="/api/confirm":
                return {"state":self.db.confirm(key,rev,body.get("item"))}
            if path=="/api/edit":
                profile=bounded_profile(body.get("profile"))
                profile["trip_id"]=key
                return {"state":self.service().edit(key,rev,profile)}
            if path=="/api/scan":
                state,result=self.service().scan(key,rev)
                return dict(state=state,elapsed_s=result["elapsed_s"])
            result=self.service().turn(key,rev,body.get("text"),body.get("clarification",""))
            return {k:result[k] for k in ("status","state","question","elapsed_s") if k in result}
        finally:
            self.lock.release()


def bounded_profile(profile):
    if not isinstance(profile,dict):
        raise ValueError("여행 조건을 입력해주세요.")
    for key in ("country","region"):
        value=profile.get(key,"")
        if not isinstance(value,str) or len(value)>100:
            raise ValueError("여행지와 국가는 각각 100자 이하로 입력해주세요.")
    for key in ("activities","purposes"):
        values=profile.get(key,[])
        if not isinstance(values,list) or len(values)>12 or any(not isinstance(v,str) or len(v)>45 for v in values):
            raise ValueError("목적과 활동은 각각 짧게 입력해주세요.")
    if profile.get("user_items") or profile.get("excluded_ids"):
        raise ValueError("품목 편집은 체크리스트에서 진행해주세요.")
    return dict(profile)


def check_id(value):
    if not isinstance(value,str) or len(value)!=32 or any(c not in "0123456789abcdef" for c in value):
        raise ValueError("여행 ID가 올바르지 않아요.")
    return value


class Handler(BaseHTTPRequestHandler):
    def log_message(self,*_):
        return

    def setup(self):
        super().setup()
        self.connection.settimeout(15)

    def write_bytes(self,code,content,kind):
        self.send_response(code)
        self.send_header("Content-Type",kind)
        self.send_header("Content-Length",str(len(content)))
        self.send_header("Cache-Control","no-store")
        self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; form-action 'self'")
        self.end_headers()
        try:
            self.wfile.write(content)
        except (BrokenPipeError,ConnectionResetError):
            pass

    def reply(self,code,value):
        self.write_bytes(code,json.dumps(value,ensure_ascii=False).encode("utf-8"),"application/json; charset=utf-8")

    def dispatch(self,write=False):
        host=f"127.0.0.1:{self.server.server_port}"
        origin=self.headers.get("Origin")
        if (self.headers.get_all("Host",[])!=[host] or (origin and origin!="http://"+host)
                or self.headers.get("Sec-Fetch-Site")=="cross-site"
                or (write and self.headers.get("X-Packing-Client")!="local")):
            self.reply(403,{"error":"로컬 서비스에서만 사용할 수 있어요."})
            return
        try:
            url=urlsplit(self.path)
            if url.scheme or url.netloc or url.fragment:
                raise ValueError("올바르지 않은 요청이에요.")
            if not write and url.path in STATIC and not url.query:
                file=ASSETS/STATIC[url.path]
                self.write_bytes(200,file.read_bytes(),mimetypes.guess_type(file.name)[0]+"; charset=utf-8")
            elif write:
                if self.headers.get_content_type()!="application/json" or self.headers.get("Transfer-Encoding"):
                    raise ValueError("JSON 요청만 받을 수 있어요.")
                size=int(self.headers.get("Content-Length","0"))
                if not 0<size<=MAX_BODY:
                    raise ValueError("입력 길이가 허용 범위를 벗어났어요.")
                data=strict_json(self.rfile.read(size).decode("utf-8"))
                self.reply(200,self.server.app.mutate(url.path,data))
            else:
                self.reply(200,self.server.app.view(url.path,url.query))
        except Conflict as exc:
            self.reply(409,{"error":str(exc)})
        except KeyError:
            self.reply(404,{"error":"요청한 여행이나 기능을 찾을 수 없어요."})
        except (ValueError,TypeError) as exc:
            message=str(exc) if any("가"<=c<="힣" for c in str(exc)) else "입력 형식이나 값을 확인해주세요."
            self.reply(400,{"error":message})
        except (OSError,RuntimeError,sqlite3.Error):
            self.reply(503,{"error":"로컬 모델이나 저장소를 사용할 수 없어요. 기존 여행은 보존했어요."})

    def do_GET(self):
        self.dispatch()

    def do_POST(self):
        self.dispatch(write=True)


class LocalServer(ThreadingHTTPServer):
    def __init__(self,app,port):
        self.app=app
        self.stop_request=None
        super().__init__(("127.0.0.1",port), Handler)

    def service_actions(self):
        if self.stop_request is not None:
            path,token=self.stop_request
            try:
                wanted=path.read_text(encoding="ascii")
            except FileNotFoundError:
                return
            if wanted==token:
                raise KeyboardInterrupt


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--port",type=int,default=8773)
    parser.add_argument("--database",type=Path,default=ROOT/".local/web/checklist.sqlite3")
    parser.add_argument("--backend",choices=("gpu","cpu"),default="gpu")
    parser.add_argument("--no-model",action="store_true",help="offline viewing and rules-only fallback")
    parser.add_argument("--stop",action="store_true",help="ask the instance on this port to stop gracefully")
    args=parser.parse_args()
    if not 0<=args.port<=65535 or (args.stop and args.port==0):
        parser.error("Invalid control port")
    control=ROOT/".local/web"
    if args.stop:
        try:
            token=(control/f"run-{args.port}.id").read_text(encoding="ascii")
        except FileNotFoundError:
            parser.error("No service control record for this port")
        (control/f"stop-{args.port}.id").write_text(token,encoding="ascii")
        return
    database=args.database.resolve()
    if not any(database.is_relative_to(ROOT/p) for p in (".local/web","evaluation/stage8")):
        parser.error("Database must be under .local/web or evaluation/stage8")
    database.parent.mkdir(parents=True,exist_ok=True)
    runtime=database.parent/("runtime-"+uuid.uuid4().hex)
    app=WebService(database,runtime,not args.no_model,args.backend)
    try:
        with LocalServer(app,args.port) as server:
            control.mkdir(parents=True,exist_ok=True)
            token=uuid.uuid4().hex
            (control/f"run-{server.server_port}.id").write_text(token,encoding="ascii")
            server.stop_request=(control/f"stop-{server.server_port}.id",token)
            print(f"http://127.0.0.1:{server.server_port}",flush=True)
            server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        app.close()


if __name__=="__main__":
    main()

