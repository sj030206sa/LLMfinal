"""Local llama.cpp boundary shared with the previously measured Gemma runner."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / ".local"))
try:
    from run_local_eval import CONTEXT, GENERATION, Server, check_model, error_kind
    from score_local_eval import conforms, strict_json
finally:
    sys.path.pop(0)


class GemmaSession(Server):
    def __init__(self, destination, backend="gpu"):
        super().__init__("gemma", backend, destination)

    def __enter__(self):
        self.model_metadata = check_model("gemma")
        super().__enter__()
        try:
            self.ready()
        except BaseException:
            self.__exit__(*sys.exc_info())
            raise
        return self

    def generate(self, request, budget, label):
        try:
            framed = self.formatted_count(request)
            if framed + budget + 1 > CONTEXT:
                return dict(error="context_budget", finish=None, output="", framed_tokens=framed)
            return self.infer(dict(request, case=label), budget, framed)
        except (OSError, RuntimeError, ValueError, KeyError, IndexError) as exc:
            return dict(error=error_kind(exc), finish=None, output="")

