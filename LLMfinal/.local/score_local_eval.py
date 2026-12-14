"""Score local role-split results against the unchanged development contract."""
import argparse
import hashlib
import json
import math
import re
import statistics
import unicodedata
from pathlib import Path

from run_local_eval import CHANGE_CASES, PACK_CASES, freeze_inputs, json_write


def strict_json(text):
    def pairs(values):
        result = {}
        for name, value in values:
            if name in result:
                raise ValueError("duplicate JSON field")
            result[name] = value
        return result

    def invalid(value):
        raise ValueError(value)

    return json.loads(text, object_pairs_hook=pairs, parse_constant=invalid)


def conforms(value, schema):
    if "anyOf" in schema:
        return any(conforms(value, item) for item in schema["anyOf"])
    if "enum" in schema:
        return value in schema["enum"]
    kind = schema.get("type")
    if kind == "object":
        return (isinstance(value, dict) and set(schema["required"]) <= value.keys() <= schema["properties"].keys()
                and all(conforms(v, schema["properties"][k]) for k, v in value.items()))
    if kind == "array":
        return isinstance(value, list) and all(conforms(v, schema["items"]) for v in value)
    if kind == "string":
        return (isinstance(value, str) and len(value) >= schema.get("minLength", 0)
                and ("pattern" not in schema or re.fullmatch(schema["pattern"], value) is not None))
    if kind == "integer":
        return type(value) is int and schema.get("minimum", -math.inf) <= value <= schema.get("maximum", math.inf)
    if kind == "boolean":
        return type(value) is bool
    if kind == "null":
        return value is None
    raise ValueError(f"unsupported schema kind {kind}")


def norm(value):
    return "".join(c for c in unicodedata.normalize("NFKC", value).casefold() if c.isalnum())


def concept_score(gold, registered, proposals=(), additional_only=False):
    alternatives = {x: k for k, ids in gold["equivalents"].items() for x in ids}
    actual = {alternatives.get(x, x) for x in registered}
    need = set(gold["conditional"] + ([] if additional_only else gold["required"]))
    new_aliases = {}
    for row in gold["new_required"]:
        target = "new:" + norm(row["name"])
        need.add(target)
        for name in [row["name"], *row["aliases"]]:
            new_aliases[norm(name)] = target
    for name in proposals:
        actual.add(new_aliases.get(norm(name), "other:" + norm(name)))
    optional = set(gold["optional"])
    hit = len(need & actual)
    prediction_count = len(actual - optional)
    p = hit / prediction_count if prediction_count else None
    r = hit / len(need) if need else None
    f1 = (2 * p * r / (p + r) if p + r else 0) if p is not None and r is not None else None
    return dict(p=p, r=r, f1=f1, hit=hit, needed=len(need), predictions=prediction_count,
                missing=sorted(need - actual), unlisted=sorted(actual - need - optional))


def average(values):
    usable = [v for v in values if v is not None]
    return statistics.mean(usable) if usable else None


def p95(values):
    return statistics.quantiles(values, n=100, method="inclusive")[94] if len(values) > 1 else (values[0] if values else None)


def main(out):
    data, funcs, design, cases = freeze_inputs()
    by_id = {r["id"]: r for r in data["catalog"]}
    aliases = funcs["name_index"](data["catalog"])
    gold = {g["scenario_id"]: g for g in data["gold"]}
    schema = {j["case"]: j["schema"] for j in design}
    units = {r["quantity"]["unit"] for r in data["catalog"]}
    change_gold = {r["case"]: r["expected"] for r in data["probes"]["changes"]}
    report = {}
    blind = []
    key = {}
    for path in sorted(out.glob("*-gpu-requests.jsonl")):
        model = path.name.split("-")[0]
        requests = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        results = {}
        for request in requests:
            case = request["case"]
            if case == "smoke":
                continue
            parsed = None
            json_ok = False
            try:
                parsed = strict_json(request["output"])
                json_ok = True
            except (ValueError, TypeError):
                pass
            ok = json_ok and conforms(parsed, schema[case])
            eligible = ok and not request.get("error") and request.get("finish") == "stop"
            sample = dict(case=case, json_ok=json_ok, schema_ok=ok,
                          success=not request.get("error"), finish=request.get("finish"),
                          error=request.get("error"), eligible=eligible)
            if case in CHANGE_CASES:
                expected = change_gold[case]
                sample["change_exact"] = eligible and parsed == {
                    "target": expected["target"], "after": expected["value"],
                    "needs_confirmation": expected["confirm"],
                }
                sample["change"] = parsed
                results[case] = sample
                continue
            rules = cases[case]
            basic = rules["basic"]
            blocked = rules["blocked"]
            verified = dict(basic)
            candidates, rejects, new, cited = [], [], [], []
            labels_seen = set()
            raw_proposals = []
            if ok:
                for item in parsed["items"]:
                    identity = funcs["resolve_selection"](item["id"], "split_name", set(by_id), aliases)
                    candidates.append(identity if identity else "<unmapped>:" + item["id"])
                    for mark in item["keys"]:
                        cited.append(dict(key=mark, item=identity or item["id"], reason=item["why"],
                                          exists=mark in {f"K{i}" for i in range(1, len(rules["context"]) + 1)}))
                    if identity is None or identity in verified or identity in blocked:
                        rejects.append(dict(id=identity or item["id"],
                                            why="unmapped" if identity is None else blocked.get(identity, "duplicate")))
                    elif eligible:
                        verified[identity] = funcs["quantity_for"](by_id[identity], rules["trip"])
                for item in parsed["new"]:
                    label = funcs["name_key"](item["name"])
                    raw_proposals.append(item["name"])
                    for mark in item["keys"]:
                        cited.append(dict(key=mark, item=item["name"], reason=item["why"],
                                          exists=mark in {f"K{i}" for i in range(1, len(rules["context"]) + 1)}))
                    if not label or label in labels_seen or label in aliases or item["name"] in by_id or item["unit"] not in units:
                        rejects.append(dict(id=item["name"], why="duplicate or invalid new item"))
                    elif eligible:
                        new.append(item)
                    labels_seen.add(label)
            extra = {x: verified[x] for x in verified.keys() - basic.keys()}
            sample.update(basic=basic, registered=verified, extra=extra, pending_new=new, raw_selected=candidates,
                          raw_new=raw_proposals, rejects=rejects, citations=cited,
                          question=parsed.get("ask", "") if ok else "",
                          blocked_hits=sorted(set(candidates) & blocked.keys()))
            if case in gold:
                g = gold[case]
                combined = concept_score(g, verified)
                sample.update(rule_score=concept_score(g, basic),
                              llm_raw_score=concept_score(g, candidates, raw_proposals, additional_only=True),
                              llm_extra_score=concept_score(g, extra, additional_only=True),
                              combined_score=combined,
                              combined_fixed_f1=(combined["f1"] or 0) if eligible else 0,
                              provisional_score=concept_score(g, verified, [x["name"] for x in new]),
                              raw_inappropriate=sorted(set(candidates) & set(g["inappropriate"])),
                              inappropriate_final=sorted(set(verified) & set(g["inappropriate"])))
            review_id = hashlib.sha256(f"{model}:{case}".encode()).hexdigest()[:10]
            key[review_id] = {"model": model, "case": case}
            blind.append(dict(review_id=review_id, case=case,
                              basic=[(i, by_id[i]["name"], q["quantity"]) for i, q in basic.items()],
                              accepted=[(i, by_id[i]["name"], q["quantity"]) for i, q in extra.items()],
                              output=parsed, pending_new=new, blocked_hits=sample["blocked_hits"],
                              citations=cited, eligible=eligible))
            results[case] = sample
        dev = [v for k, v in results.items() if k in gold]
        req = [r for r in requests if r["case"] in gold]
        latencies = [r["elapsed_s"] for r in req if not r.get("error") and "elapsed_s" in r]
        report[model] = {"cases": results, "summary": dict(
            dev_count=len(dev), request_success=sum(v["success"] for v in dev),
            json_count=sum(v["json_ok"] for v in dev), schema_count=sum(v["schema_ok"] for v in dev),
            eligible_count=sum(v["eligible"] for v in dev),
            truncated=sum(v["finish"] == "length" for v in dev),
            rules_macro=average(v["rule_score"]["f1"] for v in dev),
            llm_raw_macro=average(v["llm_raw_score"]["f1"] for v in dev),
            llm_validated_macro=average(v["llm_extra_score"]["f1"] for v in dev),
            combo_macro=average(v["combined_score"]["f1"] for v in dev),
            combo_fixed_macro=sum(v["combined_fixed_f1"] for v in dev) / 10,
            provisional_macro=average(v["provisional_score"]["f1"] for v in dev),
            macro_precision=average(v["combined_score"]["p"] for v in dev),
            macro_recall=average(v["combined_score"]["r"] for v in dev),
            median_s=statistics.median(latencies) if latencies else None, p95_s=p95(latencies),
            n_latency=len(latencies),
            blocked_hits=sum(len(v["blocked_hits"]) for v in dev),
            dev_nonexistent_citations=sum(not c["exists"] for v in dev for c in v["citations"]),
            observed_citations=sum(len(v["citations"]) for v in results.values() if "citations" in v),
            bad_keys_all=sum(not c["exists"] for v in results.values() for c in v.get("citations", [])),
            prompt_tokens=[r.get("usage", {}).get("prompt_tokens") for r in req],
            completion_tokens=[r.get("usage", {}).get("completion_tokens") for r in req],
        )}
    json_write(out / "automatic-scores.json", report)
    json_write(out / "blind-review-input.json", sorted(blind, key=lambda row: (row["case"], row["review_id"])))
    json_write(out / "blind-review-key.json", key)
    print(json.dumps({k:v["summary"] for k,v in report.items()}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    main(args.output)
