"""Retrieve real passages and combine them with the hybrid recommendation service."""
import time

from app.recommender import Recommender
from app.retrieval import GuideIndex, generate_query, passages_for, raw_query
from validation.records import check_evidence


def verify_citation(proof, hits):
    quote = proof.get("text")
    if not isinstance(quote,str) or not quote.strip():
        return None
    citation = {**proof, "quote":quote}
    try:
        check_evidence([citation],hits)
    except (KeyError, ValueError):
        return None
    for rank,hit in enumerate(hits,1):
        if all(citation[key]==hit[key] for key in ("doc_id","chunk_id","version")) and quote in hit["text"]:
            return dict(citation,title=hit["title"],rank=rank)
    return None


class TravelPacking:
    def __init__(self, session=None, index=None):
        self.engine=Recommender(session)
        self.index=GuideIndex() if index is None else index
        self.session=session

    def recommend(self, travel, *, current_item_ids=None):
        """Run query, retrieval and recommendations against a structured travel input."""
        return self.with_query(travel,current_item_ids=current_item_ids)

    def with_query(self, travel, *, cached_query=None, current_item_ids=None):
        started=time.perf_counter()
        trip=self.engine.checked_trip(travel)
        query=cached_query if cached_query is not None else generate_query(trip,self.session)
        phrases=list(dict.fromkeys([*raw_query(trip),*query["terms"]]))
        search_start=time.perf_counter()
        hits=self.index.search(phrases,method="keyword")
        search_seconds=time.perf_counter()-search_start
        result=self.engine.recommend(travel,mode="C",passages=passages_for(hits))
        for item in result["items"]:
            proof=item["evidence"]
            if proof:
                verified=verify_citation(proof,hits)
                item.update(evidence=verified,evidence_status="verified" if verified else "not_verified")
                if verified is None:
                    item["sources"].remove("rag")
        current=set(current_item_ids) if current_item_ids is not None else set(result["validation"]["basic"])
        # Semantic necessity comes from conditional LLM selections; set difference only checks presence.
        gaps=[{k:i[k] for k in ("id","name","reason","signal","evidence")}
              for i in result["items"] if i["origin"]=="llm" and i["priority"]=="conditional"
              and i["id"] not in current]
        result.update(semantic_gaps=gaps,
                      gap_reference="current_items" if current_item_ids is not None else "python_basic",
                      retrieval=dict(status="retrieved" if hits else "no_hits",query=query,phrases=phrases,
                                     elapsed_s=search_seconds,hits=hits),
                      elapsed_s=time.perf_counter()-started + (query["elapsed_s"] if cached_query is not None else 0))
        return result

