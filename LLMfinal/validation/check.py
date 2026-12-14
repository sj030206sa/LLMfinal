"""2단계 데이터 검증. 프로젝트 루트에서 python -B validation/check.py"""
import json
import re
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read(path):
    def unique_pairs(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, f"중복 JSON 키 {key}")
            result[key] = value
        return result
    return json.loads((ROOT / path).read_text(encoding="utf-8"), object_pairs_hook=unique_pairs)


def require(ok, message):
    if not ok:
        raise ValueError(message)


def norm(value):
    return "".join(ch for ch in unicodedata.normalize("NFKC", value).casefold() if ch.isalnum())


def integer(value, low, high):
    return type(value) is int and low <= value <= high


def strings(value):
    return isinstance(value, list) and all(isinstance(v, str) and v.strip() for v in value) and len(set(value)) == len(value)


def catalog(rows, rules):
    ids, labels = set(), {}
    for row in rows:
        key = row["id"]
        require(re.fullmatch(r"IT[0-9]{4}", key) and key not in ids, f"ID {key}")
        ids.add(key)
        require(row["category"] in rules["categories"] and row["description"].strip(), f"분류·설명 {key}")
        require(strings(row["aliases"]) and strings(row["evidence_terms"]) and row["evidence_terms"], f"표현 {key}")
        for label in [row["name"], *row["aliases"]]:
            word = norm(label)
            require(word and word not in labels, f"이름·동의어 충돌 {label}")
            labels[word] = key
        pos, neg = row["when"], row["unless"]
        require(strings(pos) and pos and strings(neg), f"조건 {key}")
        require(set(pos + neg) <= set(rules["tags"]) and not set(pos) & set(neg), f"조건 충돌 {key}")
        q = row["quantity"]
        require(integer(q["base"],1,10000) and q["unit"] in rules["units"] and q["policy"] in rules["quantity"], f"수량 {key}")
    for row in rows:
        alt = row["alternatives"]
        require(strings(alt) and set(alt) <= ids - {row["id"]}, f"대체 ID {row['id']}")
    return ids


def shape(value, schema, path="record"):
    """이 프로젝트 계약에서 사용하는 JSON Schema 키워드만 해석한다."""
    if "anyOf" in schema:
        for option in schema["anyOf"]:
            try:
                shape(value, option, path)
                return
            except ValueError:
                pass
        raise ValueError(path)
    if "enum" in schema:
        require(value in schema["enum"],path)
    kind = schema.get("type")
    if kind == "object":
        require(isinstance(value,dict) and set(schema["required"]) <= value.keys() <= schema["properties"].keys(),path)
        for field, item in value.items():
            shape(item, schema["properties"][field], path + "." + field)
    elif kind == "array":
        require(isinstance(value,list),path)
        for item in value:
            shape(item, schema["items"],path)
        if schema.get("uniqueItems"):
            require(len({json.dumps(x,sort_keys=True) for x in value}) == len(value),path)
    elif kind == "integer":
        require(integer(value,schema["minimum"],schema["maximum"]),path)
    elif kind == "string":
        require(isinstance(value,str) and len(value.strip())>=schema.get("minLength",0) and len(value)<=schema.get("maxLength",len(value)),path)
        if "pattern" in schema:
            require(re.fullmatch(schema["pattern"],value),path)
    elif kind == "number":
        require(type(value) in (float,int),path)
    elif kind == "boolean":
        require(type(value) is bool,path)
    elif kind == "null":
        require(value is None,path)


def trip(value, schema, ids):
    shape(value,schema)
    require(value.get("country") or value.get("region"),"국가 또는 지역 필요")
    require(value.get("nights",value["days"]-1)<value["days"],"숙박 일수")
    extras = value.get("user_items",[])
    extra_ids = [item["key"] for item in extras]
    require(len(set(extra_ids))==len(extra_ids) and all(k.startswith("X-") or k in ids for k in extra_ids),"사용자 추가 ID")
    excludes = set(value.get("excluded_ids",[]))
    require(excludes <= ids | set(extra_ids) and not excludes.intersection(extra_ids),"제외와 추가 충돌")


def gold_record(g, ids):
    groups = []
    for field in ("required","conditional","optional","inappropriate"):
        values = g[field]
        require(strings(values) and set(values)<=ids and all(not set(values)&old for old in groups),field)
        groups.append(set(values))
    targets = groups[0] | groups[1]
    require(set(g["quantity_ranges"])==targets,"수량 범위 대상")
    for low,high in g["quantity_ranges"].values():
        require(integer(low,1,10000) and integer(high,low,10000),"정답 수량")
    for base, alternatives in g["equivalents"].items():
        require(base in targets and strings(alternatives) and set(alternatives)<=ids-{base} and not groups[3].intersection(alternatives),"대체 정답")
    require(g["document_gold"] is None and g["status"]=="draft","정답 동결 상태")
    require(all(strings(g[k]) for k in ("special_checks","negative_checks","expected_topics")) and g["expected_topics"],"조건·문서 주제")
    for entry in g["new_required"]:
        require(norm(entry["name"]) and strings(entry["aliases"]) and len(entry["quantity"])==2,"신규 정답")
        lo, hi = entry["quantity"]
        require(integer(lo,1,10000) and integer(hi,lo,10000),"신규 수량")


def audit():
    for path in ROOT.rglob("*.json"):
        read(path)
    rows = read("data/catalog.json")["items"]
    ids = catalog(rows,read("config/rules.json"))
    schema = read("config/contracts.schema.json")["$defs"]
    seen, profiles = set(), set()
    for split,n in (("dev",10),("final",20)):
        scenarios = read(f"evaluation/{split}/scenarios.json")
        gold = read(f"evaluation/{split}/gold.draft.json")
        keys = {s["scenario_id"] for s in scenarios}
        require(len(scenarios)==len(keys)==len(gold)==n and not seen & keys,"분할 또는 개수")
        require(keys=={g["scenario_id"] for g in gold},"정답 연결")
        seen.update(keys)
        for scenario in scenarios:
            t = scenario["trip"]
            trip(t,schema["trip"],ids)
            require(t["trip_id"]==scenario["scenario_id"],"여행 연결")
            signature = json.dumps({k:v for k,v in t.items() if k!="trip_id"},sort_keys=True)
            require(signature not in profiles,"중복 여행")
            profiles.add(signature)
        for g in gold:
            gold_record(g,ids)
        count = sum(bool(s["trip"]["special"].strip()) for s in scenarios)
        require(split!="final" or count>=12,"최종 특별 조건 수")
        print(split,n,"special",count)
    print("catalog",len(ids),"OK")


if __name__=="__main__":
    audit()
