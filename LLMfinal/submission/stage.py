"""Build a local submission candidate from an explicit file list."""

import argparse
import hashlib
import json
from pathlib import Path
import shutil

ROOT = Path(__file__).resolve().parents[1]
FILES = (
    ".gitattributes", ".gitignore", "README.md", "setup_jimpick.bat", "start_jimpick.bat", "stop_jimpick.bat",
    ".local/run_local_eval.py", ".local/score_local_eval.py", ".local/fetch_local_models.py",
    "submission/jimpick.bat", "submission/launcher.py", "submission/runtime-sha256.json",
    "submission/stage.py", "tests/test_personal.py", "evaluation/frozen_comparison.py", "docs/추천타당성_평가계획.md",
    "app/checklist.py", "app/multiturn.py", "app/packing_rules.py", "app/pipeline.py",
    "app/recommendation_trace.py", "app/recommender.py", "app/retrieval.py", "app/trip_service.py",
    "app/web_server.py", "app/llm/local_runtime.py", "app/llm/recommendation_contract.py",
    "app/web/app.js", "app/web/index.html", "app/web/styles.css",
    "config/contracts.schema.json", "config/rules.json", "data/catalog.json", "data/state.sql",
    "data/travel_guides.json", "validation/check.py", "validation/records.py",
    "tests/test_checklist.py", "tests/test_data.py", "tests/test_pipeline.py",
    "tests/test_recommendation_contract.py", "tests/test_recommendation_trace.py",
    "tests/test_recommender.py", "tests/test_retrieval.py", "tests/test_web_server.py",
    "evaluation/test_development.py", "evaluation/independent_aggregate.json", "evaluation/dev/gold.draft.json",
    "evaluation/dev/scenarios.json",
    "evaluation/stage4/benchmark.py", "evaluation/stage4/baseline.json",
    "evaluation/stage4/gemma-dev/summary.json", "evaluation/stage5/benchmark.py",
    "evaluation/stage5/document_gold.json", "evaluation/stage5/gemma-dev/summary.json",
    "evaluation/stage6/benchmark.py", "evaluation/stage6/gemma-dev/summary.json",
    "evaluation/stage7/benchmark.py", "evaluation/stage7/final_commands.py",
    "evaluation/stage7/frozen.json", "evaluation/stage7/gemma-dev-command/summary.json",
    "evaluation/stage7/gemma-dev-final-commands/summary.json",
    "evaluation/stage8/live_web.py", "licenses/THIRD_PARTY.md", "docs/images/jimpick-home.png",
    "docs/images/jimpick-checklist-mobile.png", "docs/RUN_ENVIRONMENT.md",
)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", help="a new directory name inside .local")
    args = parser.parse_args()
    folder = (ROOT / ".local" / args.folder).resolve()
    if folder.parent != ROOT / ".local" or folder.exists():
        parser.error("Choose a new directory directly under .local")
    for item in FILES:
        source = ROOT / item
        if not source.is_file() or source.resolve() != source:
            parser.error(f"Missing or redirected candidate input: {item}")
    folder.mkdir()
    ledger = {}
    for item in FILES:
        source, target = ROOT / item, folder / item
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
        contents = target.read_bytes()
        if contents != source.read_bytes():
            raise RuntimeError(f"Source changed during staging: {item}")
        ledger[item] = {"bytes": len(contents), "sha256": hashlib.sha256(contents).hexdigest()}
    with folder.with_suffix(".manifest.json").open("x", encoding="utf-8") as report:
        json.dump(ledger, report, ensure_ascii=False, indent=2)
    print(f"{len(ledger)} files · {sum(item['bytes'] for item in ledger.values()):,} bytes")
    print(folder)


if __name__ == "__main__":
    main()
