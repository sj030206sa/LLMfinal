import json
import re
import unittest

from app.pipeline import TravelPacking, verify_citation
from app.retrieval import GuideIndex


class Session:
    def generate(self, request, budget, label):
        if label.endswith("-query"):
            return dict(output=json.dumps({"terms":["스키 고글 지참","스키 부츠 대여"]}),
                        finish="stop",error=None)
        return dict(output=json.dumps(dict(conditions=[],new=[],ask="",add=[
            dict(id="IT0181",p="conditional",src="T2",why="스키 고글로 시야 보호",e="SKI-1-IT0181")
        ]),ensure_ascii=False),finish="stop",error=None)


class PipelineTests(unittest.TestCase):
    def test_real_retrieval_with_mocked_model_selection(self):
        trip=dict(trip_id="synthetic",region="가상 지역",scope="국내",days=2,nights=1,season="겨울",
                   special="부츠는 빌리고 고글은 가져가요.",activities=["스키"])
        service=TravelPacking(Session())
        result=service.recommend(trip,current_item_ids=["IT0002"])
        self.assertEqual(result["status"],"ok")
        goggle=next(i for i in result["items"] if i["id"]=="IT0181")
        self.assertEqual(goggle["evidence"]["doc_id"],"SKI")
        self.assertEqual(goggle["sources"],["llm","rag"])
        self.assertEqual({x["id"] for x in result["semantic_gaps"]},{"IT0181"})
        self.assertFalse(any(i["id"]=="IT0183" for i in result["items"]))

    def test_no_results_and_no_model_have_safe_fallback(self):
        service=TravelPacking(index=GuideIndex([]))
        result=service.recommend(dict(trip_id="mock",region="가상",scope="국내",days=1))
        self.assertEqual(result["retrieval"]["status"],"no_hits")
        self.assertEqual(result["status"],"fallback")
        self.assertFalse(any(i["evidence"] for i in result["items"]))

    def test_reject_fabricated_quote_or_unretrieved_doc(self):
        hits=GuideIndex().search(["스키 고글 대여"])
        h=hits[0]
        proof={k:h[k] for k in ("doc_id","chunk_id","version","text")}
        self.assertEqual(verify_citation(proof,hits)["title"],h["title"])
        self.assertIsNone(verify_citation(dict(proof,text="허구 인용"),hits))
        self.assertIsNone(verify_citation(dict(proof,doc_id="NOT-RETRIEVED"),hits))

    def test_support_records_match_written_text(self):
        for guide in GuideIndex().guides:
            for item,tag,reason,source in guide["support"]:
                with self.subTest(doc=guide["doc_id"],item=item):
                    self.assertRegex(guide["text"],re.compile(reason))

