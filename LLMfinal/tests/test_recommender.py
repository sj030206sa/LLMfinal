import json
import unittest

from app.recommender import Recommender
from validation.check import read


class Output:
    def __init__(self, data=None, *, text=None, finish="stop"):
        self.data = data
        self.text = text
        self.finish = finish

    def generate(self, request, budget, label):
        self.request = request
        return dict(output=self.text if self.text is not None else json.dumps(self.data),
                    finish=self.finish, error=None)


class EngineTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.trips = {r["scenario_id"]:r["trip"] for r in read("evaluation/dev/scenarios.json")}

    def test_full_catalog_and_model_selects_extra(self):
        session = Output(dict(conditions=[],add=[
            dict(id="IT0041",p="conditional",src="T1",why="긴 도보 일정",e="")
        ],new=[],ask=""))
        result = Recommender(session).recommend(self.trips["D01"])
        self.assertEqual(result["status"],"ok")
        self.assertEqual([(r["id"],r["origin"]) for r in result["items"]],
                         [("IT0002","python_basic"),("IT0041","llm")])
        packet=json.loads(session.request["messages"][1]["content"])
        self.assertEqual(len(packet["catalog"].splitlines()),206)

    def test_invalid_model_output_falls_back(self):
        output=dict(conditions=[],add=[
            dict(id="IT9999",p="conditional",src="T1",why="잘못된 ID",e="")
        ],new=[],ask="")
        for session in (Output(output), Output(text='{"add":'), Output(output,finish="length")):
            with self.subTest(session=session):
                result = Recommender(session).recommend(self.trips["D02"])
                self.assertEqual(result["status"],"fallback")
                self.assertFalse(result["eligible"])
                self.assertTrue(all(r["origin"]=="python_basic" and r["quantity"]>0 for r in result["items"]))

    def test_invalid_input_and_valid_empty_special(self):
        engine = Recommender()
        for days in (0,True,366):
            with self.assertRaises(ValueError):
                engine.recommend(dict(self.trips["D01"],days=days))
        result = engine.recommend(dict(self.trips["D01"],special=""),mode="A")
        self.assertEqual(result["status"],"rule_only")

    def test_unspecified_overnights_and_people_are_provisional(self):
        result = Recommender().recommend(dict(trip_id="fixture",region="가상",days=3,scope="국내"),mode="A")
        self.assertIn("people", result["assumptions"])
        self.assertIn("nights", result["assumptions"])
        self.assertIn("몇 박",result["validation"]["ask"])
        self.assertNotIn("IT0015",{r["id"] for r in result["items"]})

    def test_uncertain_swimming_and_rental(self):
        engine = Recommender()
        uncertain=engine.recommend(self.trips["D09"])
        self.assertEqual(uncertain["validation"]["ask_origin"],"rule_fallback")
        self.assertIn("IT0033",uncertain["validation"]["blocked"])
        ski=engine.recommend(self.trips["D07"],mode="A")
        self.assertTrue({"IT0183","IT0184"} <= ski["validation"]["blocked"].keys())

    def test_novel_pending_and_alias_duplicate(self):
        rows=[dict(name="본폴더",qty=1,unit="개",why="제본 접지",src="T1",e="")]
        result=Recommender(Output(dict(conditions=[],add=[],new=rows,ask=""))).recommend(self.trips["D08"])
        self.assertEqual(len(result["pending"]),1)
        self.assertTrue(result["pending"][0]["id"].startswith("X-"))
        self.assertFalse(any(r["name"]=="본폴더" for r in result["items"]))
        alias=[dict(name="워킹화",qty=1,unit="개",why="도보",src="T1",e="")]
        result=Recommender(Output(dict(conditions=[],add=[],new=alias,ask=""))).recommend(self.trips["D01"])
        self.assertEqual(result["pending"],[])


if __name__ == "__main__":
    unittest.main()

