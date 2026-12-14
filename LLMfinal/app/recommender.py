"""Service-independent packing recommendations using the verified hybrid contract."""
import hashlib
import time
from copy import deepcopy

from app.llm.local_runtime import strict_json
from app.llm.recommendation_contract import norm, prepare, request_for, validate_output
from app.packing_rules import basic_recommendations, blocking_reasons, quantity_for
from validation.check import catalog, read, shape, trip as validate_trip

EMPTY = dict(conditions=[], add=[], new=[], ask="")
DEFAULTS = dict(nights=0, people=1, season="미정", purposes=[], activities=[],
                baggage="미정", laundry="미정", special="", excluded_ids=[], user_items=[])


def checked_quantity(item, trip):
    answer = quantity_for(item, trip)
    if answer["quantity"] is None and item["quantity"]["policy"] == "device" and trip["people"] == 1:
        when = item["when"]
        special = trip["special"]
        if ("노트북작업" in when and "노트북" in special) or ("카메라촬영" in when and "카메라" in special):
            answer.update(quantity=item["quantity"]["base"], status="계산")
    return answer


class Recommender:
    def __init__(self, session=None):
        self.session = session
        self.rows = read("data/catalog.json")["items"]
        self.ids = catalog(self.rows, read("config/rules.json"))
        self.trip_schema = read("config/contracts.schema.json")["$defs"]["trip"]
        self.units = {item["quantity"]["unit"] for item in self.rows}

    def checked_trip(self, trip):
        if not isinstance(trip, dict):
            raise ValueError("여행 조건은 객체로 입력해주세요.")
        result = deepcopy(DEFAULTS | trip)
        validate_trip(result, self.trip_schema, self.ids)
        return result

    def recommend(self, travel, *, mode="B", passages=()):
        started = time.perf_counter()
        trip = self.checked_trip(travel)
        if mode not in {"A", "B", "C"} or (passages and mode != "C"):
            raise ValueError("추천 모드와 문단 입력을 확인해주세요.")
        blocked = blocking_reasons(trip, self.rows)
        basic = basic_recommendations(trip, self.rows, blocked)
        packet = prepare(trip, self.rows, basic, passages)
        request = request_for(packet, self.units)
        raw, output, json_ok, schema_ok = None, None, False, False
        if mode != "A":
            if self.session is None:
                raw = dict(error="runtime_unavailable", finish=None, output="")
            else:
                budget = max(352, 150 + 60 * len(packet["allowed"]) + 45 * len(packet["sources"])
                             + 20 * len(packet["passages"]))
                raw = self.session.generate(request, budget, trip["trip_id"])
            try:
                output = strict_json(raw.get("output", ""))
                json_ok = True
                shape(output, request["contract"])
                schema_ok = True
            except (ValueError, TypeError):
                pass
        success = bool(schema_ok and raw["finish"] == "stop" and not raw.get("error"))
        verdict = validate_output(packet, output if success else EMPTY,
                                  lambda item: checked_quantity(item, trip), self.units)
        assumptions = {}
        if "people" not in travel:
            assumptions["people"] = "인원 미입력으로 수량은 1인 기준 잠정 계산"
        if "nights" not in travel and trip["days"] > 1:
            assumptions["nights"] = "숙박 미확정으로 숙박 전용 품목 보류"
            if not verdict["ask"]:
                verdict.update(ask="여행 중 숙박하나요? 숙박한다면 몇 박인가요?", ask_origin="rule_fallback")
        items = []
        for origin, values in (("python_basic", verdict["basic"]), ("llm", verdict["extra"])):
            for key, details in values.items():
                item = packet["index"][key]
                proof = details.get("evidence")
                entry = dict(id=key, name=item["name"], category=item["category"],
                             priority="essential", reason=item["description"], signal=None,
                             evidence=None, evidence_status="not_verified")
                entry.update(details)
                entry.update(origin=origin, sources=[origin] + (["rag"] if proof else []),
                             verification="quantity_pending" if details["quantity"] is None else "verified")
                items.append(entry)
        pending = []
        for item in verdict["pending_new"]:
            fingerprint = hashlib.sha256(norm(item["name"]).encode("utf-8")).hexdigest()
            pending.append(dict(item, id="X-" + fingerprint[:32], origin="llm"))
        return dict(mode=mode, status="rule_only" if mode == "A" else "ok" if success else "fallback",
                    trip=trip, assumptions=assumptions, items=items, pending=pending, validation=verdict, raw=raw,
                    raw_ids=[x["id"] for x in output["add"]] if schema_ok else [],
                    json_ok=json_ok, schema_ok=schema_ok, eligible=success,
                    elapsed_s=time.perf_counter()-started)


