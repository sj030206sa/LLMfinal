"""Offline Korean travel-guide retrieval."""
import math
import time
from collections import Counter

from app.llm.local_runtime import strict_json
from app.llm.recommendation_contract import PassageSupport, norm, schema_object
from validation.check import read, shape


def raw_query(trip):
    values = [trip["special"], *trip["activities"], *trip["purposes"], trip["season"], trip["scope"]]
    return [value for value in values if value and value != "미정"]


QUERY_SCHEMA = schema_object({
    "terms":{"type":"array","items":{"type":"string","minLength":1,"maxLength":90},"uniqueItems":True},
})
QUERY_PROMPT = """여행 준비 문서를 찾기 위한 한국어 검색 구절을 terms에 반환한다. 특별 조건을 먼저 쓰고, 함께 충족해야 하는 다른 활동도 각각 포함한다. 부정·대여·비치·미정은 의미를 뒤집거나 빼지 않는다. 입력에 없는 목적지 조건이나 날씨는 추가하지 않는다. 관련 없는 식별자와 단순 인원 정보는 빼라. 중복 없이 핵심 검색 구절 1~5개, JSON 한 객체만 출력한다.
예시: '공방이 도구를 빌려주고 나는 작업 앞치마만 챙긴다' → {"terms":["공방 도구 대여","작업 앞치마 개인 지참"]}"""


def generate_query(trip, session):
    started = time.perf_counter()
    values=raw_query(trip)
    request=dict(messages=[dict(role="system",content=QUERY_PROMPT),dict(role="user",content="\n".join(values))],
                 schema=QUERY_SCHEMA)
    response=session.generate(request, 200, trip["trip_id"] + "-query") if session else {"error":"runtime_unavailable"}
    success=False
    if response.get("finish") == "stop" and not response.get("error"):
        try:
            result=strict_json(response.get("output",""))
            shape(result,QUERY_SCHEMA)
            if 1 <= len(result["terms"]) <= 5 and all(norm(t) for t in result["terms"]):
                terms=result["terms"]
                success=True
        except (ValueError,TypeError):
            pass
    return dict(terms=terms if success else values, origin="llm" if success else "raw_fallback",
                raw=response, elapsed_s=time.perf_counter()-started)


def grams(phrases):
    return Counter(part[start:start+n] for text in phrases if (part:=norm(text))
                   for n in (2,3) for start in range(len(part)-n+1))


class GuideIndex:
    def __init__(self, guides=None):
        self.guides=read("data/travel_guides.json") if guides is None else guides
        self.terms={d["doc_id"]:{norm(t) for t in d["topics"] if norm(t)} for d in self.guides}
        if len(self.terms)!=len(self.guides):
            raise ValueError("Duplicate guide ID")
        vectors={d["doc_id"]:grams([d["title"],*d["topics"],d["text"]]) for d in self.guides}
        freq=Counter(
            g for vector in vectors.values() for g in vector)
        self.idf={g:math.log((1+len(vectors))/(1+f))+1 for g,f in freq.items()}
        self.vectors={i:self.vector(g) for i,g in vectors.items()}

    def vector(self, counts):
        weights={g:(1+math.log(n))*self.idf[g] for g,n in counts.items() if g in self.idf}
        size=math.sqrt(sum(w*w for w in weights.values())) or 1
        return {g:w/size for g,w in weights.items()}

    def search(self, phrases, method="keyword", limit=3):
        if method not in {"keyword","tfidf"}:
            raise ValueError("Unsupported search method")
        values=[norm(p) for p in phrases if norm(p)]
        if not values:
            return []
        query=self.vector(grams(phrases)) if method=="tfidf" else None
        ranked=[]
        for guide in self.guides:
            key=guide["doc_id"]
            if query is None:
                hits={token for token in self.terms[key] if len(token)>=2 and any(token in p for p in values)}
                # Short Korean stems require a phrase match and contribute less than a compound term.
                hits |= {token for token in self.terms[key] if len(token)==1 and any(token in p for p in values)
                         and token in {"걷","걸","빨"}}
                strength=sum(1+min(len(token),8)/4 for token in hits)
            else:
                strength=sum(w*self.vectors[key].get(g,0) for g,w in query.items())
            if strength > (0.04 if query is not None else 0):
                ranked.append(dict(guide,score=strength))
        return sorted(ranked,key=lambda x:(-x["score"],x["doc_id"]))[:limit]


def passages_for(hits):
    """Use real indexed chunks, one support record per explicitly supported item."""
    result=[]
    for hit in hits:
        fields={k:hit[k] for k in ("doc_id","title","chunk_id","version","text")}
        supports=hit["support"]
        if not supports:
            result.append(dict(fields,key=hit["chunk_id"]))
        for item,tag,reason,source in supports:
            result.append(dict(fields,key=hit["chunk_id"]+"-"+item,
                               support=PassageSupport(frozenset([item]),frozenset([tag]),reason,
                                                      r".+",source)))
    return result

