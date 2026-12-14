"""Start a local run, resume it later, and export both brief formats."""

import argparse
import json
from pathlib import Path
import sys

from .brief import MarketBrief, markdown, plan_lines
from .graph import execute_plan, open_graph, resume, start


def save(result, directory):
    directory.mkdir(parents=True, exist_ok=True)
    brief = MarketBrief.model_validate(result["brief"])
    (directory / "brief.json").write_text(brief.model_dump_json(indent=2) + "\n", encoding="utf-8")
    (directory / "brief.md").write_text(markdown(brief), encoding="utf-8")
    (directory / "questions.json").write_text(
        json.dumps(brief.run_notes["exchanges"], indent=2) + "\n", encoding="utf-8"
    )
    return directory


def main():
    parser = argparse.ArgumentParser(description="Research a role and location using real postings.")
    subs = parser.add_subparsers(dest="action", required=True)
    new = subs.add_parser("run")
    new.add_argument("request")
    new.add_argument("--source", choices=["nyc", "adzuna"], default="nyc")
    new.add_argument("--target", type=int, default=30)
    cont = subs.add_parser("resume")
    cont.add_argument("thread")
    cont.add_argument("answer")
    for p in (new, cont):
        p.add_argument(
            "--out", type=Path, help="Directory for the JSON, Markdown and clarification transcript"
        )
    args = parser.parse_args()
    try:
        with open_graph() as graph:
            result = (
                start(graph, args.request, args.source, args.target, preview_plan=True)
                if args.action == "run"
                else resume(graph, args.thread, args.answer, preview_plan=True)
            )
            if result["status"] == "planned":
                print("Search plan", *plan_lines(result["search_plan"]), sep="\n", flush=True)
                result = execute_plan(graph, result["thread"])
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    if result["status"] == "needs_input":
        print(f"Thread {result['thread']}")
        for question in result["questions"]:
            print(question)
        if choices := result.get("role_choices"):
            for index, title in enumerate(choices, 1):
                print(f"  {index}. {title}")
            print("Enter the numbers separated by commas, or enter all.")
        print(f'Continue with python -m scout resume {result["thread"]} "your answer"')
        return 0
    if result["status"] == "error":
        print(result["message"], file=sys.stderr)
        return 1
    destination = args.out or Path(".scout/exports") / result["thread"]
    save(result, destination)
    print(result["brief"]["summary"])
    print(f"Saved the brief and question history to {destination.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
