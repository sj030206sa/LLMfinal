import unittest

from app.retrieval import GuideIndex, generate_query, passages_for
from app.recommender import Recommender


class RetrievalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.index = GuideIndex()

    def test_keywords_respond_to_changed_activity(self):
        cold = self.index.search(["눈밭에서 개인 카메라로 촬영하고 삼각대는 대여"])
        book = self.index.search(["제본 수업 본폴더를 지참"])
        self.assertEqual(cold[0]["doc_id"],"PHOTO")
        self.assertEqual(book[0]["doc_id"],"CRAFT")
        self.assertFalse({r["doc_id"] for r in cold} == {r["doc_id"] for r in book})

    def test_tfidf_is_ranked_without_duplicates(self):
        hits = self.index.search(["제본 수업에서 본폴더로 접지"],method="tfidf")
        self.assertEqual(hits[0]["doc_id"],"CRAFT")
        self.assertEqual(len(hits),len({r["doc_id"] for r in hits}))
        self.assertEqual(self.index.search([""]),[])

    def test_query_fallback_does_not_claim_model_success(self):
        trip = Recommender().checked_trip(dict(trip_id="synthetic",scope="국내",region="가상 지역",
                                              days=1,special="수영은 하지 않아요."))
        result = generate_query(trip,None)
        self.assertEqual(result["origin"],"raw_fallback")
        self.assertIn(trip["special"],result["terms"])

    def test_chunks_keep_indexed_text_and_identity(self):
        hits = self.index.search(["스키 부츠 폴 대여 고글"])
        first = hits[0]
        self.assertEqual(first["doc_id"],"SKI")
        record = passages_for(hits)[0]
        self.assertEqual((record["doc_id"],record["chunk_id"],record["text"]),
                         (first["doc_id"],first["chunk_id"],first["text"]))

