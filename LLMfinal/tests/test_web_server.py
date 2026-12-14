import http.client
import json
import tempfile
import unittest
from pathlib import Path

from app.web_server import Busy, InteractiveGemmaSession, WebService, model_lock
from evaluation.stage8.live_web import active


class Budget:
    def formatted_count(self,request):
        return 3191

    def infer(self,job,budget,framed):
        return dict(budget=budget,framed_tokens=framed)


class WebTests(unittest.TestCase):
    def setUp(self):
        root=Path(__file__).resolve().parents[1]/".local/tmp"
        self.directory=tempfile.TemporaryDirectory(dir=root)
        self.addCleanup(self.directory.cleanup)
        directory=Path(self.directory.name)
        self.app=WebService(directory/"test.sqlite3",directory/"runtime",False)

    def call(self,port,path,body=None,headers=None):
        c=http.client.HTTPConnection("127.0.0.1",port,timeout=8)
        base={"Content-Type":"application/json","X-Packing-Client":"local"}
        try:
            c.request("GET" if body is None else "POST",path,
                      None if body is None else json.dumps(body),base|(headers or {}))
            r=c.getresponse()
            content=r.read().decode("utf-8-sig")
            return r.status,content,r.getheader("Content-Security-Policy")
        finally:
            c.close()

    def test_runtime_preserves_context_and_project_model_lock(self):
        session=Budget()
        result=InteractiveGemmaSession.generate(session,{"schema":{}} ,940,"synthetic")
        self.assertEqual(result["budget"],903)
        self.assertEqual(result["requested_budget"],940)
        session.formatted_count=lambda request:4000
        self.assertEqual(InteractiveGemmaSession.generate(session,{},940,"synthetic")["error"],"context_budget")
        path=Path(self.directory.name)/"lock"
        with model_lock(path),self.assertRaises(Busy),model_lock(path):
            self.fail("Lock should be exclusive")

    def test_assets_and_reject_unlisted_files(self):
        with active(self.app) as port:
            status,content,csp=self.call(port,"/")
            self.assertEqual(status,200)
            self.assertIn("여행 계획",content)
            self.assertIn("frame-ancestors 'none'",csp)
            self.assertEqual(self.call(port,"/data/catalog.json")[0],404)

    def test_cross_origin_and_duplicate_mutations_are_blocked(self):
        with active(self.app) as port:
            self.assertEqual(self.call(port,"/api/new",{},{"Origin":"http://other.invalid"})[0],403)
            self.assertEqual(self.call(port,"/api/new",{},{"X-Packing-Client":""})[0],403)
            with self.app.lock:
                self.assertEqual(self.call(port,"/api/new",{})[0],409)
            self.assertIsNone(self.app.trip_service)

    def test_model_free_read_and_failure_never_look_like_model_success(self):
        with active(self.app) as port:
            self.assertEqual(self.call(port,"/api/performance")[0],200)
            self.assertIsNone(self.app.trip_service)
            request={"profile":{"region":"가상","scope":"국내","days":1}}
            _,one,_=self.call(port,"/api/new",request)
            _,two,_=self.call(port,"/api/new",request)
            records=[json.loads(x)["state"] for x in (one,two)]
            self.assertNotEqual(records[0]["profile"]["trip_id"],records[1]["profile"]["trip_id"])
            self.assertTrue(all(r["recommendation_status"]=="fallback" for r in records))
            self.assertTrue(all(len(r["items"])==1 for r in records))

