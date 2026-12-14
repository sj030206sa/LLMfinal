import tempfile
import unittest
from pathlib import Path

from app.checklist import Checklist
from app.recommendation_trace import failure_code,summarize
from app.trip_service import TripService


def result(status="ok",raw=None):
    basic=dict(id="IT0002",name="결제 수단",origin="python_basic",quantity=1,priority="essential",reason="기본")
    ai=dict(id="IT0041",name="걷기 편한 신발",origin="llm",quantity=1,priority="conditional",reason="도보",
            evidence_status="verified",evidence=dict(origin="python_verified",doc_id="WALK"))
    return dict(trip=dict(trip_id="test",days=1),items=[basic,ai] if status=="ok" else [basic],
                pending=[],status=status,raw=raw,json_ok=False,schema_ok=False,
                validation=dict(exclusions=[{"status":"rent","id":"IT0098"}],conditions=[],rejected=[]),
                retrieval=dict(query=dict(origin="llm",terms=["가상 도보"],raw={"output":"원시 입력 보존 금지"}),
                              status="retrieved",hits=[]))


class TraceTests(unittest.TestCase):
    def test_source_and_evidence_are_measured(self):
        trace=summarize(result())
        self.assertEqual(trace["gemma_ids"],["IT0041"])
        self.assertEqual(trace["basic_count"],1)
        self.assertEqual(trace["exclusions"],{"rent":1})
        self.assertEqual(trace["evidence"],{"python_verified":1})
        self.assertEqual(trace["query"]["terms"],["가상 도보"])
        self.assertNotIn("raw",trace["query"])

    def test_failure_codes_are_separate(self):
        for raw,valid_json,expected in [
            ({"error":"timeout"},False,"timeout"),({"error":"URLError"},False,"connection"),
            ({"finish":"length"},False,"truncated"),({"finish":"stop"},False,"invalid_json"),
            ({"finish":"stop"},True,"invalid_schema"),({"error":"runtime_unavailable"},False,"runtime_unavailable")]:
            with self.subTest(expected=expected):
                self.assertEqual(failure_code(raw,json_ok=valid_json),expected)

    def test_failure_records_without_altering_existing_checklist(self):
        class NoModel:
            def recommend(self,*args,**kwargs):
                return result("fallback",{"error":"timeout"})
        with tempfile.TemporaryDirectory(dir=".local/tmp") as tmp:
            store=Checklist(Path(tmp)/"test.sqlite3")
            initial=store.apply(result())
            called=[]
            service=TripService(store,NoModel(),lambda *args:called.append(args))
            with self.assertRaises(ValueError):
                service.edit("test",initial["revision"],initial["profile"])
            self.assertEqual(store.get("test"),initial)
            self.assertEqual(called,[("edit","timeout")])

