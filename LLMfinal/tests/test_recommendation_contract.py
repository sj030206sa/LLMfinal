import json
import unittest
from pathlib import Path

from app.llm.recommendation_contract import PassageSupport, prepare, request_for, validate_output


ROOT = Path(__file__).resolve().parents[1]
CATALOG = json.loads((ROOT / "data/catalog.json").read_text(encoding="utf-8"))["items"]
UNITS = {row["quantity"]["unit"] for row in CATALOG}


def travel(special, activities=(), excluded=()):
    return dict(special=special, activities=list(activities), excluded_ids=list(excluded),
                scope="국내", nights=1, baggage="기내")


def selection(item_id, src="T1", why="오래 걷는 일정에 편한 신발이 필요", evidence=""):
    return dict(id=item_id, p="conditional", src=src, why=why, e=evidence)


def draft(add=(), new=()):
    return dict(conditions=[], add=list(add), new=list(new), ask="")


def count(item):
    return dict(quantity=item["quantity"]["base"], unit=item["quantity"]["unit"], status="계산")


class RecommendationContractTests(unittest.TestCase):
    def test_full_catalog_is_sent_and_exclusion_has_authority(self):
        t = travel("많이 걷지만 가끔 보이는 수영장이 있어도 수영하지 않아요.", ("도보", "수영"))
        packet = prepare(t, CATALOG, {"IT0002": {"quantity": 1}})
        job = request_for(packet, UNITS)
        prompt = json.loads(job["messages"][1]["content"])
        self.assertEqual(len(prompt["catalog"].splitlines()), 206)
        self.assertEqual(set(line.split()[0] for line in prompt["catalog"].splitlines()),
                         {item["id"] for item in CATALOG})
        self.assertIn("IT0033", packet["non_pack"])
        self.assertNotIn("IT0033", packet["allowed"])
        self.assertIn("IT0041", packet["allowed"])

    def test_rent_and_provided_apply_to_the_item(self):
        packet = prepare(travel("회의장에 리모컨이 있어요. 제 노트북으로 발표해요. 삼각대는 빌리고 카메라는 가져가요.",
                                ("발표",)), CATALOG, {})
        self.assertEqual(packet["non_pack"]["IT0091"][0], "provided")
        self.assertEqual(packet["non_pack"]["IT0098"][0], "rent")
        self.assertIn("IT0088", packet["allowed"])
        self.assertIn("IT0094", packet["allowed"])

    def test_excluded_generic_last_word_and_duplicates_are_rejected(self):
        t = travel("베개는 가져가지 않아요. 많이 걸을 거예요.")
        packet = prepare(t, CATALOG, {})
        pillow = next(item["id"] for item in CATALOG if item["name"] == "여행용 베개")
        self.assertIn(pillow, packet["non_pack"])
        row = selection("IT0041", src="T2")
        result = validate_output(packet,draft(add=[row,row,selection("IT9999")]),count,UNITS)
        self.assertEqual(set(result["extra"]),{"IT0041"})
        self.assertIn(("duplicate","IT0041"),result["rejected"])
        self.assertIn(("unknown_id","IT9999"),result["rejected"])

    def test_evidence_needs_actual_text_reason_and_matching_item(self):
        p = dict(key="A",doc_id="doc",chunk_id="1",version="v1",text="오래 걷는 날에는 편한 신발을 준비한다.",
                 support=PassageSupport(frozenset({"IT0041"}),frozenset({"장시간도보"}),"걷|도보","걷.*신발"))
        packet=prepare(travel("오래 걷는 일정이에요."),CATALOG,{},[p])
        for why, key, verified in [
            ("오래 걷기 때문에", "A", True),
            ("휴대전화 방수 목적", "A", False),
            ("오래 걷기 때문에", "missing", False),
        ]:
            with self.subTest(why=why,key=key):
                result=validate_output(packet,draft(add=[selection("IT0041",why=why,evidence=key)]),count,UNITS)
                proof=result["extra"]["IT0041"]["evidence"]
                self.assertEqual(bool(proof),verified)
                if proof:
                    self.assertEqual(proof["text"],p["text"])

    def test_new_items_are_pending_and_registered_aliases_are_rejected(self):
        t=travel("활판 실습에 조판봉을 가져가요. 워킹화도 별도로 챙겨요.")
        packet=prepare(t,CATALOG,{})
        attrs=dict(qty=1,unit="개",why="활판 실습에 필요",e="")
        proposed=[dict(name="조판봉",src="T1",**attrs),dict(name="워킹화",src="T2",**attrs)]
        result=validate_output(packet,draft(new=proposed),count,UNITS)
        self.assertEqual([row["status"] for row in result["pending_new"]],["pending_review"])
        self.assertEqual(result["extra"],{})
        self.assertIn(("new_duplicate","워킹화"),result["rejected"])

    def test_missing_citation_is_joined_only_when_unambiguous(self):
        p=dict(key="A",doc_id="doc",chunk_id="1",version="v1",text="오래 걷는 날에는 편한 신발을 준비한다.",
               support=PassageSupport(frozenset({"IT0041"}),frozenset({"장시간도보"}),"걷|도보","걷.*신발"))
        t=travel("오래 걷는 일정이에요.")
        for passages, expected in [([p],"python_verified"),([p,dict(p,key="B")],None)]:
            with self.subTest(count=len(passages)):
                result=validate_output(prepare(t,CATALOG,{},passages),draft(add=[selection("IT0041")]),count,UNITS)
                evidence=result["extra"]["IT0041"]["evidence"]
                self.assertEqual(evidence["origin"] if evidence else None,expected)


if __name__ == "__main__":
    unittest.main()
