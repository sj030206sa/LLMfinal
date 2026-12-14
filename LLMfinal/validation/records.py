"""저장 직전 레코드의 구조·참조 검증. 의미 판정은 별도 입력이다."""
from validation.check import norm, require, shape


def check_evidence(evidence, hits):
    for e in evidence:
        require(any(all(e[k] == h[k] for k in ("doc_id","version","chunk_id"))
                    and e["quote"] in h["text"] for h in hits), "검색 문맥에 없는 인용")


def proposal(value, schema, rows, hits):
    shape(value,schema)
    require(norm(value["name"]) == value["normalized"] and value["normalized"],"정규화 이름")
    aliases = {norm(label) for row in rows for label in [row["name"],*row["aliases"]]}
    check_evidence(value["evidence"],hits)
    if value["support"]=="supported":
        require(value["evidence"],"근거 부족")
    if value["decision"]=="accepted_optional":
        require(value["normalized"] not in aliases and value["duplicate_of"] is None,"기존 품목 중복")
        require(value["condition_match"] and not value["conflict"] and value["quantity_valid"]
                and value["safety"]=="clear" and value["user_confirmed"],"신규 후보 승인 조건")
        require(value["support"]=="supported","근거 없는 제안은 확인 대기 또는 사용자 직접 추가")


def checklist(value,schema):
    shape(value,schema)
    require(value["shortage"] == max(0,value["required"]-value["packed"]), "부족 수량")
    require(value["complete"] == (value["packed"]>=value["required"]), "준비 상태")

def llm_output(value, schema, ids):
    shape(value,schema)
    selected = [row["id"] for row in value["selected"]]
    require(set(selected)<=ids and len(selected)==len(set(selected)),"등록 ID 또는 중복")
    names = [norm(row["name"]) for row in value["proposed"]]
    require(all(names) and len(names)==len(set(names)),"중복 신규 제안")


def change(value,schema):
    shape(value,schema)
    target = value["target"]
    for field in ("before","after"):
        v = value[field]
        if v is None and field=="after" and value["needs_confirmation"] and not value["valid"]:
            continue
        if target=="days":
            require(type(v) is int and 1<=v<=365,"변경 기간")
        elif target=="baggage":
            require(v in ("기내","위탁","혼합","미정"),"변경 수하물")
        else:
            require(isinstance(v,list) and all(isinstance(x,str) and x.strip() for x in v)
                    and len(v)==len(set(v)), "목적·활동 목록")
    if target in ("purposes","activities") and value["valid"]:
        require(set(value["before"])<=set(value["after"]),"추가 요청의 기존 값 유실")
    if not value["valid"] or value["needs_confirmation"]:
        require(not any(value[k] for k in ("added","removed","quantity_changes")),"확인 전 변경")
