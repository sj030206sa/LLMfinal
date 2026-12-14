"""Orchestrate saved checklist operations and LLM calls."""
import time

from app.multiturn import change, interpret
from app.recommendation_trace import failure_code, summarize


class TripService:
    def __init__(self, checklist, pipeline, on_failure=None):
        self.checklist=checklist
        self.pipeline=pipeline
        self.on_failure=on_failure

    def _recommend(self, profile, operation, **kwargs):
        result=self.pipeline.recommend(profile,**kwargs)
        if result["status"]=="fallback" and self.on_failure:
            self.on_failure(operation,summarize(result)["failure"])
        return result

    def create(self, profile):
        return self.checklist.apply(self._recommend(profile,"create"))

    def edit(self,key,revision,profile):
        self._state(key,revision)
        if profile["trip_id"]!=key:
            raise ValueError("여행 ID가 다릅니다.")
        return self.checklist.apply(self._recommend(profile,"edit"),revision,"form")

    def _state(self,key,revision):
        from app.checklist import Conflict
        state=self.checklist.get(key)
        if state["revision"]!=revision:
            raise Conflict("다른 변경이 먼저 저장됐어요. 새로고침해주세요.")
        return state

    def scan(self,key,revision):
        state=self._state(key,revision)
        result=self._recommend(state["profile"],"scan",current_item_ids=[i["id"] for i in state["items"]])
        return self.checklist.candidates(key,revision,result),result

    def turn(self,key,revision,text,clarification=""):
        started=time.perf_counter()
        state=self._state(key,revision)
        interpreted=interpret(self.pipeline.session,state,text,clarification)
        result=None
        if interpreted["command"] is None and self.on_failure:
            self.on_failure("interpret",failure_code(interpreted["raw"]))
        try:
            profile=change(state["profile"],interpreted["command"],text)
            if profile==state["profile"]:
                return dict(status="unchanged",state=state,interpretation=interpreted,
                            elapsed_s=time.perf_counter()-started)
            result=self._recommend(profile,"turn_recommend")
            after=self.checklist.apply(result,revision,"llm")
        except ValueError as exc:
            return dict(status="held",state=state,question=str(exc),interpretation=interpreted,
                        recommendation=result,elapsed_s=time.perf_counter()-started)
        return dict(status="applied",state=after,interpretation=interpreted,recommendation=result,
                    elapsed_s=time.perf_counter()-started)

