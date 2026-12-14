"""Stage 3 recommendation boundary. All catalog rows remain visible to the model."""
import json
import re
import unicodedata
from dataclasses import dataclass
from typing import Callable


def norm(text):
    return "".join(c for c in unicodedata.normalize("NFKC", text).casefold() if c.isalnum())


def mention(text, term):
    if not term:
        return False
    return re.search(r"(?<![가-힣A-Za-z0-9])" + re.escape(term)
                     + r"(?:(?:으로|에서|까지|이라|이고|이랑|과|와|은|는|을|를|이|가|도|만|로|에|의|에선)"
                       r"(?=[^가-힣A-Za-z0-9]|$)|(?=[^가-힣A-Za-z0-9]|$))",
                     text, re.IGNORECASE) is not None


# Phrase-to-tag rules only supply eligibility signals. They do not add recommendations.
PHRASES = {
    "장시간도보": r"(?:오래|많이)\s*(?:걷|걸)|장시간\s*도보|워킹화|발에\s*익은\s*신발",
    "등산": r"등산|산길|산행",
    "발표": r"발표|프레젠테이션",
    "노트북작업": r"노트북(?:으로|을|에서)|랩톱(?:으로|을)",
    "카메라촬영": r"카메라(?:로|를|로는|로만)|개인\s*카메라",
    "추움": r"눈밭|한랭|한파|몹시\s*추|추운\s*(?:곳|날씨)|영하",
    "아이수면": r"(?:아이|유아|어린이).*(?:안고\s*자|수면|잠자리|잘\s*때)",
    "소음민감": r"귀마개|소리(?:가|에)\s*신경|소음(?:이|에)\s*(?:민감|신경)",
    "종이독서": r"(?:책|종이책)(?:을|를)\s*읽|종이\s*독서",
    "야영취침": r"침낭|야영\s*(?:취침|잠자리)",
    "자영야영": r"(?:자체|직접)\s*텐트|텐트를\s*가져",
    "스키": r"스키|설상",
    "수영": r"수영|물에\s*들어가|물놀이",
}
# These short forms are unambiguous only in the relevant structured activity.
SKI_FORMS = {"스키 부츠": ("부츠",), "스키 폴": ("폴",), "스키 고글": ("고글",)}
RENT = re.compile(r"빌리|빌려|빌릴|빌리고|대여|렌탈")
PROVIDED = re.compile(r"비치|제공|(?:회의장|현장|숙소|호텔)에.*있")
DENIED = re.compile(r"제외|(?:가져가지|챙기지|지참하지|쓰지|사용하지|수영하지)\s*않|안\s*(?:가져|챙겨|해|하)")
UNCERTAIN = re.compile(r"미정|모르겠|아직\s*(?:몰|정하지)|확정되지|할지|들어갈지")
UNSAFE = re.compile(r"폭발물|총기|탄약|마약|금지\s*물품")


@dataclass(frozen=True)
class PassageSupport:
    item_ids: frozenset[str]
    trip_tags: frozenset[str]
    reason_pattern: str
    passage_pattern: str
    source_pattern: str = "."


def clauses(text):
    # Conjunction boundaries retain negative or rental predicates on their own clause.
    text = re.sub(r"(빌리고|제공되고|비치되고)(?=\s)", r"\1.", text)
    return [part.strip() for part in re.split(r"[.!?。\n,;]+|지만(?=\s)", text) if part.strip()]


def names_for(item, trip):
    contextual = ()
    if "스키" in trip.get("activities", ()):
        contextual = SKI_FORMS.get(item["name"], ())
    if item["name"] == "발표 리모컨" and ("발표" in trip.get("activities", ()) or "발표" in trip["special"]):
        contextual = ("리모컨",)
    return [item["name"], *item["aliases"], *contextual]


def prepare(trip, catalog, basic, passages=()):
    index = {item["id"]: item for item in catalog}
    if len(index) != len(catalog) or not set(basic) <= index.keys():
        raise ValueError("Invalid catalog or basic recommendation")
    parts = clauses(trip["special"])
    parts.extend(trip.get("activities", ()))
    sources = {f"T{i}": text for i, text in enumerate(dict.fromkeys(parts), 1)}
    facts = {"기본"}
    if trip.get("nights", 0):
        facts.add("숙박")
    if trip.get("scope") == "해외":
        facts.add("해외")
    if trip.get("baggage") in {"혼합", "위탁"}:
        facts.add("위탁")
    names = {i: names_for(item, trip) for i, item in index.items()}
    suffixes = {}
    for i, item in index.items():
        words = item["name"].split()
        if len(words) > 1 and len(words[-1]) >= 2:
            suffixes.setdefault(words[-1], set()).add(i)
    tags_by_source, allowed, non_pack, withheld, source_status = {}, {}, {}, set(), {}
    for i in trip.get("excluded_ids", ()):
        if i in index:
            non_pack[i] = ("exclude", "")
    for src, text in sources.items():
        tags = {tag for tag, regex in PHRASES.items() if re.search(regex, text)}
        tags.update(tag for tag in PHRASES if norm(tag) == norm(text))
        hits = {i for i, labels in names.items() if any(mention(text, name) for name in labels)}
        condition = ("exclude" if DENIED.search(text) else "uncertain" if UNCERTAIN.search(text)
                     else "rent" if RENT.search(text) else "provided" if PROVIDED.search(text) else "")
        source_status[src] = condition or "activity"
        tags_by_source[src] = set() if condition else tags
        if condition:
            for suffix, matches in suffixes.items():
                if len(matches)==1 and mention(text,suffix):
                    hits.update(matches)
            if "수영" in tags or re.search(r"물에\s*들어갈|수영", text):
                hits.update(i for i, item in index.items()
                            if {"수영", "야외수영"} & set(item["when"]) or "수영안함" in item["unless"])
                withheld.update({"수영", "야외수영"})
            for i in hits:
                non_pack.setdefault(i, (condition, src))
    active = facts | (set().union(*tags_by_source.values()) - withheld)
    for src, text in sources.items():
        tags = tags_by_source[src] - withheld
        if DENIED.search(text) or UNCERTAIN.search(text) or RENT.search(text) or PROVIDED.search(text):
            continue
        for i, item in index.items():
            if i in non_pack or i in basic or set(item["unless"]) & active:
                continue
            if any(mention(text, name) for name in names[i]) or (
                    set(item["when"]) <= active and set(item["when"]) & tags):
                allowed.setdefault(i, []).append(src)
    return dict(index=index, sources=sources, source_status=source_status,
                basic={i:q for i,q in basic.items() if i not in non_pack},
                non_pack=non_pack, allowed=allowed, active=active, passages={p["key"]: p for p in passages})


def schema_object(fields):
    return {"type": "object", "properties": fields, "required": list(fields),
            "additionalProperties": False}


def request_for(prepared, units, structured=True):
    eligible_ids = list(prepared["allowed"])
    sources = list(prepared["sources"])
    evidence = ["", *prepared["passages"]]
    text = {"type": "string"}
    choices = lambda values: {"enum": values}
    array = lambda child: {"type":"array", "items": child}
    reason = {"type":"string", "minLength":1, "maxLength":70}
    references = dict(src=choices(["", *sources]), why=reason, e=choices(evidence))
    additions = (array(schema_object(dict(id=choices(eligible_ids),
                 p=choices(["conditional","optional"]), **references)))
                 if eligible_ids else choices([[]]))
    schema = schema_object({
        "conditions": array(schema_object(dict(src=choices(["", *sources]),
                     status=choices(["activity","exclude","rent","provided","uncertain"]), label=reason))),
        "add": additions,
        "new": array(schema_object(dict(name=reason, qty={"type":"integer","minimum":1,"maximum":10000},
                    unit=choices(sorted(units)), **references))),
        "ask": text,
    })
    payload = {
        "sources": prepared["sources"],
        "grounded": {i:[prepared["index"][i]["name"], src[0]]
                     for i, src in prepared["allowed"].items()},
        "python_basic": list(prepared["basic"]),
        "do_not_pack": {i:[status, src] for i, (status, src) in sorted(prepared["non_pack"].items())},
        "passages": {k:p["text"] for k,p in prepared["passages"].items()},
        "catalog": "\n".join(f"{item_id} {item['name']}" for item_id,item in prepared["index"].items()),
    }
    prompt = """여행자의 특수 조건만 처리한다. sources는 원문과 확정 활동이다. catalog는 모든 등록 ID와 이름이다.
grounded의 ID는 조건에 연결된 추가 후보이다. 이 중 직접 필요한 품목을 골라 add에 넣는다. python_basic과 do_not_pack은 add나 new에 넣지 않는다.
add의 id는 IT0001 같은 실제 등록 ID다. ID마다 한 행만. src는 grounded에 지정된 T 번호, why는 필요 이유 한 구절, p는 직접 필요하면 conditional, 편의면 optional.
e는 passages가 그 품목과 이유를 직접 뒷받침할 때만 해당 키다. 없거나 사용자가 그 활동을 안 하면 빈 문자열이다.
conditions에는 중복 의미 없이 원문의 특수 조건을 src와 status(activity,exclude,rent,provided,uncertain) 및 짧은 label로 기록한다. 대여·비치·제외의 품목 목록은 Python이 조립한다. 그 목록을 출력에서 되풀이하지 않는다.
new에는 원문에 명시되고 카탈로그에 없는 이름·수량·단위만. 개인 지참이 명확하면 수량 기본 1을 쓴다. 이름이 다른 물건의 ID를 대신 쓰지 않는다. 예를 들어 원문이 도장 수업에 인주를 개인 지참하라고 하고 catalog에 인주가 없으면 new에 인주 1개를 넣는다.
활동 미정이면 그 준비물을 추천하지 말고 ask에 확인 질문. 없으면 빈 문자열. JSON 한 객체. 키 순서 conditions,add,new,ask.
예시 형식: {"conditions":[{"src":"T1","status":"activity","label":"야간 걷기"}],"add":[{"id":"IT9999","p":"conditional","src":"T1","why":"야간 이동 조명","e":""}],"new":[],"ask":""}
예시 ID는 실제 추천에 사용하지 않는다."""
    messages = [dict(role="system", content=prompt),
                dict(role="user", content=json.dumps(payload, ensure_ascii=False, separators=(",",":")))]
    return {"messages":messages, "schema":schema if structured else None, "contract":schema}


def validate_output(prepared, output, quantity_for: Callable, units):
    index = prepared["index"]
    sources = prepared["sources"]
    blocked = prepared["non_pack"]
    allowed = prepared["allowed"]
    extra, rejected, pending, citations = {}, [], [], []
    aliases = {norm(x) for item in index.values() for x in (item["name"], *item["aliases"])}

    def supports(passage, item_id, source, reason):
        support = passage.get("support")
        return bool(support and item_id in support.item_ids
                    and support.trip_tags <= prepared["active"]
                    and not DENIED.search(reason)
                    and re.search(support.source_pattern, source)
                    and re.search(support.reason_pattern, reason)
                    and re.search(support.passage_pattern, passage["text"]))

    seen = set()
    for row in output["add"]:
        i, src = row["id"], row["src"]
        why = row["why"].strip()
        if i in seen or i in prepared["basic"]:
            rejected.append(("duplicate", i))
        elif i not in index:
            rejected.append(("unknown_id", i))
        elif i in blocked:
            rejected.append(("blocked", i))
        elif src not in allowed.get(i, ()) or not why:
            rejected.append(("unsupported_condition", i))
        else:
            proof = None
            if row["e"]:
                p = prepared["passages"].get(row["e"])
                verified = bool(p and supports(p,i,sources[src],why))
                if verified:
                    proof = {k: p[k] for k in ("doc_id","chunk_id","version","text")} | {"origin":"llm"}
                citations.append(dict(id=i,key=row["e"],exists=p is not None,supported=verified,origin="llm"))
            else:
                matches = [p for p in prepared["passages"].values() if supports(p,i,sources[src],why)]
                if len(matches) == 1:
                    p = matches[0]
                    proof = {k: p[k] for k in ("doc_id","chunk_id","version","text")} | {"origin":"python_verified"}
                    citations.append(dict(id=i,key=p["key"],exists=True,supported=True,origin="python_verified"))
            extra[i] = dict(priority=row["p"], reason=why, signal=sources[src], evidence=proof,
                            evidence_status="verified" if proof else "not_verified", **quantity_for(index[i]))
        seen.add(i)
    seen_new = set()
    for row in output["new"]:
        name = row["name"].strip()
        label = norm(name)
        src = sources.get(row["src"], "")
        duplicate = label in aliases or label in seen_new or name in index
        relevant = bool(label and mention(src, name) and row["why"].strip() and
                        not any(check.search(src) for check in (DENIED, RENT, PROVIDED, UNCERTAIN)))
        bounded = type(row["qty"]) is int and 1 <= row["qty"] <= 10000 and row["unit"] in units
        if row["e"]:
            citations.append(dict(id=name,key=row["e"],exists=row["e"] in prepared["passages"],supported=False))
        if duplicate or not relevant or not bounded or UNSAFE.search(name):
            rejected.append(("new_duplicate" if duplicate else "new_requires_review", name))
        else:
            pending.append(dict(name=name, quantity=row["qty"], unit=row["unit"], reason=row["why"].strip(),
                                signal=src, status="pending_review", evidence=None,
                                evidence_status="not_verified"))
        seen_new.add(label)
    conditions, seen_sources = [], set()
    for row in output["conditions"]:
        src = row["src"]
        if src not in seen_sources and prepared["source_status"].get(src)==row["status"] and row["label"].strip():
            conditions.append(row)
            seen_sources.add(src)
    ask = output["ask"].strip()
    ask_origin = "llm" if ask else None
    if not ask and "uncertain" in prepared["source_status"].values():
        ask = "아직 확정되지 않은 활동을 실제로 진행하나요?"
        ask_origin = "rule_fallback"
    exclusions = [dict(id=i,src=src,status=status) for i,(status,src) in blocked.items()]
    return dict(basic=prepared["basic"], extra=extra, exclusions=exclusions,
                blocked=blocked, rejected=rejected, pending_new=pending, citations=citations,
                conditions=conditions, ask=ask, ask_origin=ask_origin)
