import tempfile
import unittest
from pathlib import Path

from app.checklist import Checklist, Conflict
from app.multiturn import change
from app.trip_service import TripService


def profile(days=4):
    return dict(trip_id="test",days=days,nights=days-1,activities=[],purposes=["관광"],baggage="혼합")


def result(days=4,include=True,status="ok"):
    item=dict(id="IT0016",name="양말",quantity=days,priority="essential",reason="일별 교체",unit="켤레")
    return dict(trip=profile(days),items=[item] if include else [],pending=[],status=status,
                validation=dict(exclusions=[],ask=""),semantic_gaps=[])


class ChecklistTests(unittest.TestCase):
    def setUp(self):
        root=Path(__file__).resolve().parents[1]/".local/tmp"
        self.folder=tempfile.TemporaryDirectory(dir=root)
        self.addCleanup(self.folder.cleanup)
        self.path=Path(self.folder.name)/"check.sqlite3"
        self.db=Checklist(self.path)

    def test_quantity_math_and_revision_conflicts(self):
        state=self.db.apply(result())
        self.assertEqual(state["items"][0]["shortage"],4)
        for packed,shortage,done in [(3,1,False),(4,0,True),(6,0,True),(0,4,False)]:
            before=state["revision"]
            state=self.db.packed("test",before,"IT0016",packed)
            self.assertEqual((state["items"][0]["shortage"],state["items"][0]["complete"]),(shortage,done))
            with self.assertRaises(Conflict):
                self.db.packed("test",before,"IT0016",1)
        for value in (-1,True,10001):
            with self.assertRaises(ValueError):
                self.db.packed("test",state["revision"],"IT0016",value)

    def test_increase_decrease_reappearance_and_restart(self):
        state=self.db.apply(result())
        state=self.db.packed("test",state["revision"],"IT0016",4)
        state=self.db.apply(result(6),state["revision"])
        self.assertEqual((state["items"][0]["shortage"],state["items"][0]["packed"]),(2,4))
        state=self.db.packed("test",state["revision"],"IT0016",6)
        state=self.db.apply(result(4),state["revision"])
        self.assertEqual((state["items"][0]["shortage"],state["items"][0]["packed"]),(0,6))
        state=self.db.apply(result(4,False),state["revision"])
        self.assertEqual(state["items"],[])
        restored=Checklist(self.path)
        self.assertEqual(restored.get("test"),state)
        state=restored.apply(result(),state["revision"])
        self.assertEqual(state["items"][0]["packed"],6)

    def test_rollback_invalid_quantity_and_failed_regeneration(self):
        state=self.db.apply(result())
        state=self.db.packed("test",state["revision"],"IT0016",1)
        for bad in (result(6,status="fallback"), result(0)):
            with self.assertRaises(ValueError):
                self.db.apply(bad,state["revision"])
            self.assertEqual(self.db.get("test"),state)

    def test_user_accepts_candidate_and_new_item_is_optional(self):
        state=self.db.apply(result(include=False))
        candidate=result()
        candidate["semantic_gaps"]=[{"id":"IT0016"}]
        x="X-"+("f"*32)
        candidate["pending"]=[dict(id=x,name="본폴더",quantity=1,unit="개",reason="제본")]
        state=self.db.candidates("test",state["revision"],candidate)
        self.assertEqual(state["items"],[])
        state=self.db.confirm("test",state["revision"],x)
        self.assertEqual(state["items"][0]["priority"],"optional")
        state=self.db.confirm("test",state["revision"],"IT0016")
        self.assertEqual(len(state["items"]),2)

    def test_unsafe_or_unsupported_commands_do_not_apply(self):
        source=profile()
        default={"target":"duration","operation":"delta","number":2,"value":"","reference":"current",
                 "anchor":"이틀 더","question":""}
        self.assertEqual(change(source,default,"이틀 더 머물래.")["days"],6)
        for patch in ({"number":-9},{"target":"shell"},{"anchor":"거짓"},{"question":"며칠?"}):
            with self.assertRaises(ValueError):
                change(source,dict(default,**patch),"이틀 더 머물래.")
        wrong=dict(default,target="baggage",operation="set",number=0,value="미정",anchor="준비물을 다 지워줘")
        with self.assertRaises(ValueError):
            change(source,wrong,"준비물을 다 지워줘.")
        with self.assertRaises(ValueError):
            change(source,dict(default,anchor="이틀 더"),"이틀 더 갈 수도 있어.")
        self.assertEqual(change(source,default,"이틀 더 머물래.")["nights"],3)

