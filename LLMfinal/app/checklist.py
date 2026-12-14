"""Transactional checklist storage on the existing SQLite schema."""
import json
import sqlite3
import hashlib
from contextlib import contextmanager
from pathlib import Path

from app.llm.recommendation_contract import norm
from app.recommendation_trace import summarize
from validation.check import ROOT, read


class Conflict(ValueError):
    pass


def encode(value):
    return json.dumps(value, ensure_ascii=False)


def payload(item, required, packed):
    shortage = None if required is None else max(0, required - packed)
    return dict(item, quantity=required, packed=packed, shortage=shortage,
                complete=shortage == 0, check="unknown" if shortage is None else
                "complete" if shortage == 0 else "partial" if packed else "missing")


class Checklist:
    def __init__(self, path):
        self.path = str(path)
        rows = read("data/catalog.json")["items"]
        self.catalog = {r["id"]: r["name"] for r in rows}
        self.units = {r["id"]:r["quantity"]["unit"] for r in rows}
        self.names = {}
        for r in rows:
            for label in [r["name"], *r["aliases"]]:
                self.names.setdefault(norm(label), set()).add(r["id"])
        with self.connection() as db:
            db.executescript("BEGIN IMMEDIATE;\n" + (ROOT / "data/state.sql").read_text(encoding="utf-8")
                .replace("CREATE TABLE ", "CREATE TABLE IF NOT EXISTS ")
                .replace("CREATE VIEW ", "CREATE VIEW IF NOT EXISTS ") + """
                CREATE TABLE IF NOT EXISTS user_preference (
                    trip_id TEXT NOT NULL REFERENCES trip, item_key TEXT NOT NULL,
                    name TEXT NOT NULL, custom_quantity INTEGER CHECK(custom_quantity BETWEEN 1 AND 10000),
                    excluded INTEGER NOT NULL DEFAULT 0, added INTEGER NOT NULL DEFAULT 0,
                    PRIMARY KEY(trip_id,item_key)
                ) STRICT;
                CREATE TABLE IF NOT EXISTS checklist_aux (
                    trip_id TEXT PRIMARY KEY REFERENCES trip,
                    content TEXT NOT NULL CHECK(json_valid(content))
                ) STRICT;
                COMMIT;""")
            db.executemany("INSERT OR IGNORE INTO catalog_ref VALUES (?,?)", self.catalog.items())

    @contextmanager
    def connection(self, write=False):
        db = sqlite3.connect(self.path, timeout=8)
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA foreign_keys=ON")
        try:
            with db:
                db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                yield db
        finally:
            db.close()

    def _read(self, db, key):
        row = db.execute("SELECT * FROM trip WHERE trip_id=?", (key,)).fetchone()
        if row is None:
            raise KeyError("여행을 찾을 수 없어요.")
        aux = db.execute("SELECT content FROM checklist_aux WHERE trip_id=?", (key,)).fetchone()
        state = json.loads(aux["content"]) if aux else {}
        rows = db.execute("""SELECT r.details, c.required, c.packed
            FROM checklist c JOIN recommendation r USING(trip_id,item_key)
            WHERE c.trip_id=? AND c.active=1 AND c.excluded=0
            ORDER BY c.item_key""", (key,))
        items = [payload(json.loads(r["details"]), r["required"], r["packed"]) for r in rows]
        for item in state.get("unknown", []):
            p = db.execute("SELECT packed FROM packing WHERE trip_id=? AND item_key=?",
                           (key, item["id"])).fetchone()
            items.append(payload(item, None, p["packed"] if p else 0))
        prefs = db.execute("SELECT * FROM user_preference WHERE trip_id=?", (key,)).fetchall()
        by_id = {item["id"]:item for item in items}
        excluded = []
        for pref in prefs:
            ident = pref["item_key"]
            item = by_id.get(ident)
            if pref["excluded"]:
                excluded.append(dict(id=ident, name=pref["name"]))
                by_id.pop(ident,None)
                continue
            if item is None and pref["added"]:
                count = db.execute("SELECT packed FROM packing WHERE trip_id=? AND item_key=?", (key,ident)).fetchone()
                item = payload(dict(id=ident,name=pref["name"],priority="optional",category="개인 준비물",
                                    origin="user",reason="사용자가 여행 목록에 직접 추가했어요.",unit=self.units.get(ident,"개")),1,count[0] if count else 0)
            if item is not None:
                quantity = pref["custom_quantity"]
                by_id[ident] = payload(dict(item, quantity_overridden=quantity is not None,
                                            user_added=bool(pref["added"])), quantity if quantity is not None else item["quantity"],item["packed"])
        hidden = {r["id"] for r in excluded} | set(by_id)
        return dict(excluded=excluded, profile=json.loads(row["profile"]), revision=row["revision"], items=list(by_id.values()),
                    pending=[i for i in state.get("pending",[]) if i["id"] not in hidden],
                    candidates=[i for i in state.get("candidates",[]) if i["id"] not in hidden],
                    search=state.get("search", []), recommendation_status=state.get("status", ""),
                    recent=state.get("recent", []), diff=state.get("diff", {}), question=state.get("question", ""),
                    trace=state.get("trace"), scan_trace=state.get("scan_trace"))

    def get(self, key):
        with self.connection() as db:
            return self._read(db, key)

    def trips(self):
        with self.connection() as db:
            return [json.loads(r[0]) for r in db.execute("SELECT profile FROM trip ORDER BY rowid DESC")]

    def _before(self, db, key, revision):
        prior = self._read(db, key)
        if type(revision) is not int or prior["revision"] != revision:
            raise Conflict("다른 변경이 먼저 저장됐어요. 새로고침한 뒤 다시 시도해주세요.")
        return prior

    def _aux(self, db, key):
        return json.loads(db.execute("SELECT content FROM checklist_aux WHERE trip_id=?", (key,)).fetchone()[0])

    def _save_aux(self, db, key, aux):
        db.execute("""INSERT INTO checklist_aux VALUES (?,?) ON CONFLICT(trip_id)
                   DO UPDATE SET content=excluded.content""", (key, encode(aux)))

    def _advance(self, db, key):
        db.execute("UPDATE trip SET revision=revision+1 WHERE trip_id=?", (key,))

    def _item(self, db, key, item, *, novel=False):
        item_id = item["id"]
        if novel:
            db.execute("""INSERT INTO trip_item VALUES (?,?,NULL,?,?, 'llm_new','accepted')
                          ON CONFLICT(trip_id,item_key) DO UPDATE SET review='accepted'""",
                       (key, item_id, item["name"], norm(item["name"])))
        else:
            if item_id not in self.catalog:
                raise ValueError("등록 품목을 확인할 수 없어요.")
            db.execute("INSERT OR IGNORE INTO trip_item VALUES (?,?,?,NULL,NULL,'catalog','accepted')",
                       (key, item_id, item_id))
        if item["quantity"] is not None:
            if type(item["quantity"]) is not int or not 1 <= item["quantity"] <= 10000:
                raise ValueError("필요 수량이 잘못됐어요.")
            db.execute("""INSERT INTO recommendation VALUES (?,?,?,?,1,0,?)
                       ON CONFLICT(trip_id,item_key) DO UPDATE SET required=excluded.required,
                       priority=excluded.priority,active=1,excluded=0,details=excluded.details""",
                       (key, item_id, item["quantity"], item["priority"], encode(item)))

    def apply(self, result, revision=None, origin="create"):
        trip = result["trip"]
        key = trip["trip_id"]
        with self.connection(write=True) as db:
            if revision is None:
                db.execute("INSERT INTO trip VALUES (?,0,?)", (key, encode(trip)))
                before = None
                recent = []
            else:
                before = self._before(db, key, revision)
                if result["status"] != "ok":
                    raise ValueError("추천 갱신에 실패해 기존 상태를 보존했어요.")
                recent = before["recent"]
                db.execute("UPDATE trip SET profile=? WHERE trip_id=?", (encode(trip),key))
                self._advance(db, key)
            blocked = {r["id"] for r in result["validation"]["exclusions"]}
            previous = [i for i in before["items"] if i.get("user_confirmed")] if before else []
            items = {}
            for item in result["items"]:
                if item["id"] in items or item["id"] in blocked:
                    raise ValueError("중복 또는 제외 품목이 있어 저장할 수 없어요.")
                items[item["id"]] = item
            for item in previous:
                if item.get("quantity_overridden"):
                    row = db.execute("SELECT details FROM recommendation WHERE trip_id=? AND item_key=?", (key,item["id"])).fetchone()
                    if row:
                        item = dict(json.loads(row[0]),user_confirmed=True)
                if item["id"] not in blocked:
                    clean = {k:v for k,v in item.items() if k not in {"packed","shortage","complete","check"}}
                    items[item["id"]] = dict(items.get(item["id"],clean), user_confirmed=True)
            db.execute("UPDATE recommendation SET active=0 WHERE trip_id=?", (key,))
            for item in items.values():
                self._item(db,key,item,novel=item["id"].startswith("X-"))
            pending = [i for i in result["pending"] if i["id"] not in items]
            unknown = [i for i in items.values() if i["quantity"] is None]
            hits = result.get("retrieval",{}).get("hits",[])
            search = [{k:h[k] for k in ("doc_id","title","chunk_id","text")} for h in hits]
            aux = dict(unknown=unknown, pending=pending, candidates=[], search=search,
                       recent=recent, status=result["status"], question=result["validation"].get("ask",""),
                       trace=summarize(result))
            self._save_aux(db,key,aux)
            after = self._read(db,key)
            if before:
                diff = difference(before,after)
                recent = [*recent[-2:],{"origin":origin,"conditions":{k:v for k,v in diff["conditions"].items() if k!="special"}}]
                self._save_aux(db,key,dict(aux,diff=diff,recent=recent))
            return self._read(db,key)

    def customize(self, key, revision, action, item_id=None, name=None, quantity=None):
        if action not in ("add","exclude","restore","quantity","automatic"):
            raise ValueError("준비물 수정 방식을 확인해주세요.")
        if action in ("add","quantity") and (type(quantity) is not int or not 1 <= quantity <= 10000):
            raise ValueError("필요 수량은 1부터 10000 사이의 정수여야 해요.")
        with self.connection(write=True) as db:
            state = self._before(db,key,revision)
            active = {r["id"]:r for r in state["items"]}
            removed = {r["id"]:r for r in state["excluded"]}
            if action == "add":
                if not isinstance(name,str) or not 1 <= len(name.strip()) <= 60 or not name.isprintable():
                    raise ValueError("품목명은 1~60자로 입력해주세요.")
                name = name.strip()
                normalized = norm(name)
                if not normalized:
                    raise ValueError("품목명을 확인해주세요.")
                matches = self.names.get(normalized,set())
                if len(matches)>1:
                    raise ValueError("별칭이 여러 품목과 겹쳐요. 정확한 품목명을 사용해주세요.")
                if matches:
                    item_id = next(iter(matches))
                    name = self.catalog[item_id]
                    db.execute("INSERT OR IGNORE INTO trip_item VALUES (?,?,?,NULL,NULL,'catalog','accepted')",(key,item_id,item_id))
                else:
                    saved = db.execute("SELECT item_key FROM trip_item WHERE trip_id=? AND normalized_name=?", (key,normalized)).fetchone()
                    item_id = saved[0] if saved else "X-"+hashlib.sha256(normalized.encode("utf8")).hexdigest()[:32]
                    if not saved:
                        db.execute("INSERT INTO trip_item VALUES (?,?,NULL,?,?,'user','accepted')",(key,item_id,name,normalized))
                if item_id in active or item_id in removed:
                    raise ValueError("이미 등록된 품목이에요. 수량 변경이나 복원을 이용해주세요.")
            else:
                available = removed if action == "restore" else active
                if not isinstance(item_id,str) or item_id not in available:
                    raise ValueError("수정할 품목을 확인해주세요.")
                name = available[item_id]["name"]
            db.execute("INSERT OR IGNORE INTO user_preference(trip_id,item_key,name) VALUES (?,?,?)",(key,item_id,name))
            if action == "add":
                db.execute("UPDATE user_preference SET added=1,custom_quantity=?,excluded=0 WHERE trip_id=? AND item_key=?",(quantity,key,item_id))
            elif action in ("exclude","restore"):
                if action == "restore":
                    known = db.execute("SELECT 1 FROM recommendation WHERE trip_id=? AND item_key=? AND active=1", (key,item_id)).fetchone()
                    unknown = self._aux(db,key).get("unknown",[])
                    if not known and all(i["id"]!=item_id for i in unknown):
                        db.execute("UPDATE user_preference SET added=1 WHERE trip_id=? AND item_key=?",(key,item_id))
                db.execute("UPDATE user_preference SET excluded=? WHERE trip_id=? AND item_key=?",(int(action=="exclude"),key,item_id))
            else:
                db.execute("UPDATE user_preference SET custom_quantity=? WHERE trip_id=? AND item_key=?",(quantity if action=="quantity" else None,key,item_id))
            self._advance(db,key)
            return self._read(db,key)

    def packed(self,key,revision,item_id,n):
        if type(n) is not int or not 0 <= n <= 10000:
            raise ValueError("챙긴 수량은 0부터 10000 사이의 정수로 입력해주세요.")
        with self.connection(write=True) as db:
            state = self._before(db,key,revision)
            if item_id not in {i["id"] for i in state["items"]}:
                raise ValueError("현재 체크리스트에 없는 품목이에요.")
            db.execute("""INSERT INTO packing(trip_id,item_key,packed) VALUES (?,?,?)
                ON CONFLICT(trip_id,item_key) DO UPDATE SET packed=excluded.packed,updated_at=CURRENT_TIMESTAMP""",
                (key,item_id,n))
            self._advance(db,key)
            return self._read(db,key)

    def candidates(self,key,revision,result):
        with self.connection(write=True) as db:
            state = self._before(db,key,revision)
            if result["status"] != "ok":
                raise ValueError("누락 검사를 완료하지 못했어요.")
            aux = self._aux(db,key)
            gaps = {g["id"] for g in result["semantic_gaps"]}
            active = {r["id"] for r in state["items"]}
            aux["candidates"] = [i for i in result["items"] if i["id"] in gaps-active and i["quantity"] is not None]
            aux["pending"] = [i for i in result["pending"] if i["id"] not in active]
            aux["scan_trace"] = summarize(result)
            self._save_aux(db,key,aux)
            self._advance(db,key)
            return self._read(db,key)

    def confirm(self,key,revision,item_id):
        with self.connection(write=True) as db:
            prior = self._before(db,key,revision)
            if item_id in {r["id"] for r in prior["excluded"]}:
                raise ValueError("제외한 품목은 복원 후 사용할 수 있어요.")
            aux = self._aux(db,key)
            candidates = {i["id"]:i for i in aux["candidates"]}
            pending = {i["id"]:i for i in aux["pending"]}
            if item_id in pending:
                item = dict(pending.pop(item_id), category="개인 준비물", priority="optional", sources=["llm"])
            elif item_id in candidates:
                item = candidates.pop(item_id)
            else:
                raise ValueError("확인할 후보를 찾지 못했어요.")
            self._item(db,key,dict(item,user_confirmed=True),novel=item_id.startswith("X-"))
            self._save_aux(db,key,dict(aux,candidates=list(candidates.values()),pending=list(pending.values())))
            self._advance(db,key)
            return self._read(db,key)


def difference(before, after):
    conditions = {k: [before["profile"].get(k),v] for k,v in after["profile"].items()
                  if before["profile"].get(k) != v}
    a,b = ({i["id"]:i for i in s["items"]} for s in (before,after))
    kept = sorted(a.keys() & b.keys())
    return dict(conditions=conditions, added=[b[k] for k in sorted(b.keys()-a.keys())],
                removed=[a[k] for k in sorted(a.keys()-b.keys())],
                changed=[dict(id=k,name=b[k]["name"],before=a[k]["quantity"],after=b[k]["quantity"],
                              packed=b[k]["packed"],shortage_before=a[k]["shortage"],shortage_after=b[k]["shortage"],
                              reason_changed=a[k]["reason"]!=b[k]["reason"],evidence_changed=a[k].get("evidence")!=b[k].get("evidence"))
                         for k in kept if any(a[k].get(f)!=b[k].get(f) for f in ("quantity","evidence","reason"))],
                retained=sum(a[k]["packed"]==b[k]["packed"] and b[k]["packed"]>0 for k in kept))

