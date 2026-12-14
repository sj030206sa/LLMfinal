import tempfile
import unittest
from pathlib import Path

from app.checklist import Checklist, Conflict
from test_checklist import result


class PersonalChecklistTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / 'fake.sqlite3'
        self.store = Checklist(self.path)
        self.state = self.store.apply(result())

    def edit(self, action, **kwargs):
        self.state = self.store.customize("test", self.state["revision"], action, **kwargs)
        return self.state

    def test_required_quantity_survives_turn_and_returns_to_auto(self):
        self.state = self.store.packed("test",0,"IT0016",2)
        self.edit("quantity",item_id="IT0016",quantity=7)
        self.state = self.store.apply(result(6),self.state["revision"])
        item=self.state["items"][0]
        self.assertEqual((item["quantity"],item["packed"],item["shortage"]),(7,2,5))
        self.edit("automatic",item_id="IT0016")
        self.assertEqual(self.state["items"][0]["quantity"],6)

    def test_exclude_restore_and_restart(self):
        self.edit("exclude",item_id="IT0016")
        self.state=self.store.apply(result(6),self.state["revision"])
        self.assertEqual(Checklist(self.path).get("test")["items"],[])
        self.edit("restore",item_id="IT0016")
        self.assertEqual(self.state["items"][0]["quantity"],6)

    def test_freeform_item_packing_and_source(self):
        self.edit("add",name="가상 여행 노트",quantity=3)
        item=next(i for i in self.state["items"] if i.get("user_added"))
        self.state=self.store.packed("test",self.state["revision"],item["id"],1)
        self.state=self.store.apply(result(5),self.state["revision"])
        item=next(i for i in Checklist(self.path).get("test")["items"] if i.get("user_added"))
        self.assertEqual((item["origin"],item["quantity"],item["packed"]),("user",3,1))

    def test_duplicate_invalid_and_stale_writes(self):
        for action, args in [("add",dict(name="양말",quantity=1)),("quantity",dict(item_id="IT0016",quantity=0)),("add",dict(name="",quantity=1))]:
            with self.assertRaises(ValueError):
                self.edit(action,**args)
        self.edit("add",name="가상 소품",quantity=2)
        with self.assertRaises(Conflict):
            self.store.customize("test",0,"exclude","IT0016")
        with self.assertRaises(ValueError):
            self.edit("add",name="가상 소품",quantity=1)


    def test_restore_after_automatic_item_disappears(self):
        self.edit("exclude",item_id="IT0016")
        self.state=self.store.apply(result(include=False),self.state["revision"])
        self.edit("restore",item_id="IT0016")
        self.assertEqual(self.state["items"][0]["name"],"양말")

    def test_scanned_excluded_item_cannot_be_confirmed(self):
        self.edit("exclude",item_id="IT0016")
        found=result()
        found["semantic_gaps"]=[{"id":"IT0016"}]
        self.state=self.store.candidates("test",self.state["revision"],found)
        self.assertEqual(self.state["candidates"],[])
        with self.assertRaises(ValueError):
            self.store.confirm("test",self.state["revision"],"IT0016")
