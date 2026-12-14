"""Baseline rule and quantity functions extracted from the role-split pilot notebook."""
import re


def blocking_reasons(trip, catalog):
    """Check structured exclusions and explicit, item-local Korean cues."""
    reasons = {item_id:"명시 제외 ID" for item_id in trip.get("excluded_ids",[])}
    clauses = re.split(r"[.!?。！？\n,;]+|(?:하고|하지만|이며|인 반면)",trip.get("special",""))
    cues = r"(?:빌리|빌려|빌릴|대여|제공|(?:지참하지|가져가지|챙기지|쓰지|사용하지)\s*않|안\s*가져|안\s*챙겨|제외)"
    positive = r"(?:직접\s*(?:가져|챙겨)|개인\s*지참|꼭\s*가져)"
    for clause in clauses:
        if re.search(r"수영(?:은|을)?\s*(?:하지\s*않|안\s*(?:해|하))",clause):
            for item in catalog:
                if "수영안함" in item["unless"]:
                    reasons.setdefault(item["id"],"수영 안 함")
        for item in catalog:
            for label in [item["name"],*item["aliases"]]:
                if not label:
                    continue
                match = re.search(r"(?<![가-힣A-Za-z0-9])"+re.escape(label)
                                  +r"(?:은|는|을|를|이|가|도)?\s*(?:현장(?:에서)?\s*)?"+cues,clause)
                if match:
                    reason="지참 충돌 · 확인 필요" if re.search(positive,clause) else "명시 대여·제공·제외"
                    reasons.setdefault(item["id"],reason)
    return reasons


def quantity_for(item, trip):
    policy = item["quantity"]["policy"]
    base = item["quantity"]["base"]
    quantity = None
    if policy=="shared":
        quantity=base
    elif policy=="personal" and (trip["people"]==1 or set(item["when"])<={"기본","해외","숙박"}):
        quantity=base*trip["people"]
    elif policy=="wash" and set(item["when"])<={"기본","해외","숙박"}:
        cycle=re.search(r"(\d+)\s*일마다|이틀마다|사흘마다",trip.get("special",""))
        if trip.get("laundry")!="가능":
            quantity=base*trip["people"]*trip["days"]
        elif cycle:
            interval=int(cycle[1]) if cycle[1] else (2 if cycle[0]=="이틀마다" else 3)
            if interval>0:
                quantity=base*trip["people"]*min(trip["days"],interval)
    elif policy=="night" and trip["nights"]>0 and trip["people"]==1:
        quantity=base
    if type(quantity) is not int or not 1<=quantity<=10000:
        return dict(quantity=None,unit=item["quantity"]["unit"],status="수량 확인 필요")
    return dict(quantity=quantity,unit=item["quantity"]["unit"],status="계산")


def basic_recommendations(trip,catalog,blocked):
    active={"기본"}
    if trip["scope"]=="해외":
        active.add("해외")
    if trip["nights"]>0:
        active.add("숙박")
    return {item["id"]:quantity_for(item,trip) for item in catalog
            if item["when"] and set(item["when"])<=active and item["id"] not in blocked}
