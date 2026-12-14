import copy
import sqlite3
import unittest
from validation.check import ROOT, audit, catalog, gold_record, norm, read, shape, trip
from validation.records import check_evidence, checklist, proposal


class DataTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows=read("data/catalog.json")["items"]
        cls.rules=read("config/rules.json")
        cls.ids={r["id"] for r in cls.rows}
        cls.schema=read("config/contracts.schema.json")["$defs"]

    def test_real_data(self):
        audit()

    def test_bad_catalog(self):
        for patch in ({"id":"bad"},{"aliases":["여 권"]},{"category":"?"},{"when":["?"]},
                      {"unless":["해외"]},{"alternatives":["IT9999"]},
                      {"quantity":{"base":True,"unit":"권","policy":"personal"}},
                      {"quantity":{"base":1,"unit":"?","policy":"personal"}}):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                catalog([self.rows[0] | patch],self.rules)
        with self.assertRaises(ValueError):
            catalog([self.rows[0],self.rows[0]],self.rules)

    def test_trip(self):
        base={"trip_id":"fixture","days":1,"region":"가상 지역","scope":"국내"}
        trip(base,self.schema["trip"],self.ids)
        for patch in ({"nights":1},{"days":False},{"excluded_ids":["IT9999"]},{"people":0},{"region":""}):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                trip(base|patch,self.schema["trip"],self.ids)

    def test_invalid_gold(self):
        g=read("evaluation/dev/gold.draft.json")[0]
        with self.assertRaises(ValueError):
            gold_record(g|{"inappropriate":g["required"]},self.ids)
        with self.assertRaises(ValueError):
            gold_record(g|{"quantity_ranges":{}},self.ids)

    def test_minimal_model_contract(self):
        shape({"selected":[],"proposed":[]},self.schema["llm"])
        with self.assertRaises(ValueError):
            shape({"selected":["여권"]},self.schema["llm"])

    def test_quote_scope(self):
        e={"doc_id":"fixture","version":"1","chunk_id":"a","quote":"가상 문장"}
        h={**e,"text":"가상 문장입니다."}
        check_evidence([e],[h])
        for patch in ({"version":"2"},{"chunk_id":"b"},{"quote":"다른 주장"}):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                check_evidence([e|patch],[h])

    def test_new_candidate(self):
        e={"doc_id":"fixture","version":"1","chunk_id":"p","quote":"접지 도구"}
        hits=[{**e,"text":"접지 도구를 지참한다."}]
        base={"trip_id":"D08","key":"X-"+"0"*32,"name":"본폴더","normalized":"본폴더",
              "reason":"제본 접지용","signal":"제본 수업","quantity":1,"unit":"개","duplicate_of":None,
              "condition_match":True,"conflict":False,"quantity_valid":True,"safety":"clear",
              "evidence":[e],"support":"supported","decision":"accepted_optional","user_confirmed":True}
        proposal(base,self.schema["proposal_review"],self.rows,hits)
        for patch in ({"name":"워킹화","normalized":"워킹화"},{"evidence":[]},{"conflict":True},
                      {"user_confirmed":False},{"safety":"blocked"},{"quantity":0}):
            with self.subTest(patch=patch), self.assertRaises(ValueError):
                proposal(base|patch,self.schema["proposal_review"],self.rows,hits)

    def test_checklist_math(self):
        data={"trip_id":"D","key":"IT0001","required":6,"packed":4,"shortage":2,"complete":False,
              "priority":"essential","active":True,"user_added":False,"excluded":False,"updated_at":"fixture"}
        checklist(data,self.schema["checklist"])
        with self.assertRaises(ValueError):
            checklist(data|{"complete":True},self.schema["checklist"])

    def test_sql_state_and_constraints(self):
        db=sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.executescript((ROOT/"data/state.sql").read_text(encoding="utf-8"))
        db.executemany("INSERT INTO catalog_ref VALUES (?,?)",[(r["id"],r["name"]) for r in self.rows])
        key=next(r["id"] for r in self.rows if r["name"]=="속옷")
        db.execute("INSERT INTO trip VALUES ('demo',0,'{}')")
        db.execute("INSERT INTO trip_item VALUES ('demo',?,?,NULL,NULL,'catalog','accepted')",(key,key))
        db.execute("INSERT INTO recommendation VALUES ('demo',?,4,'essential',1,0,'{}')",(key,))
        db.execute("INSERT INTO packing(trip_id,item_key,packed) VALUES ('demo',?,4)",(key,))
        db.execute("UPDATE recommendation SET active=0")
        db.execute("UPDATE recommendation SET active=1,required=6")
        self.assertEqual(db.execute("SELECT required,packed,shortage,complete FROM checklist").fetchone(),(6,4,2,0))
        x="X-"+"1"*32
        db.execute("INSERT INTO trip_item VALUES ('demo',?,NULL,'접지 주걱','접지주걱','llm_new','review')",(x,))
        db.execute("INSERT INTO recommendation VALUES ('demo',?,1,'optional',1,0,'{}')",(x,))
        self.assertEqual(db.execute("SELECT count(*) FROM checklist").fetchone()[0],1)
        db.execute("UPDATE trip_item SET review='accepted' WHERE item_key=?",(x,))
        self.assertEqual(db.execute("SELECT count(*) FROM checklist").fetchone()[0],2)
        with self.assertRaises(sqlite3.IntegrityError):
            db.execute("INSERT INTO packing(trip_id,item_key,packed) VALUES ('other',?,1)",(x,))
        with self.assertRaises(sqlite3.IntegrityError):
            db.execute("UPDATE packing SET packed=-1")

    def test_invalid_model_id(self):
        from validation.records import llm_output
        data={"selected":[{"id":"IT9999","signal":"도보","reason":"걷기"}],"proposed":[]}
        with self.assertRaises(ValueError):
            llm_output(data,self.schema["llm"],self.ids)

    def test_change(self):
        from validation.records import change
        base={"trip_id":"D","revision":1,"request":"이틀 늘려줘","target":"days","before":4,"after":6,
              "valid":True,"needs_confirmation":False,"added":[],"removed":[],"quantity_changes":[],"retained":[]}
        change(base,self.schema["change"])
        change(base|{"after":None,"valid":False,"needs_confirmation":True},self.schema["change"])
        with self.assertRaises(ValueError):
            change(base|{"after":"이틀"},self.schema["change"])
