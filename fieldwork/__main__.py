"""Run with python -m fieldwork [serve|ask|check]."""

import argparse
import json
import sys
from pathlib import Path

from .agent import LIMIT, PROMPTS, investigate
from .planner import TOOLS


def read(path, binary=False):
    if path is None:
        return None
    with path.open("rb") as stream:
        data = stream.read(LIMIT + 1)
    if len(data) > LIMIT:
        raise ValueError("Each input is limited to 4 MB.")
    return data if binary else data.decode("utf-8")


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="python -m fieldwork", description="Investigate business metrics locally."
    )
    commands = parser.add_subparsers(dest="command")
    web = commands.add_parser("serve", help="Open the local investigation workspace")
    web.add_argument("--port", type=int, default=8765)
    web.add_argument("--open", action="store_true")
    ask = commands.add_parser("ask", help="Run one investigation")
    ask.add_argument("question")
    ask.add_argument("--case", choices=["auto", *TOOLS], default="auto")
    ask.add_argument("--lang", choices=["zh", "en"])
    ask.add_argument(
        "--input",
        type=Path,
        help="Trial events, funnel CSV, or PDF Atlas evidence JSON",
    )
    ask.add_argument(
        "--audit", type=Path, help="Funnel Audit JSON to reconcile with the CSV"
    )
    ask.add_argument(
        "--pdf", type=Path, help="Optional source PDF to check against Atlas export"
    )
    ask.add_argument("--as-of", help="UTC cutoff for trial events")
    ask.add_argument("--baseline", default="before")
    ask.add_argument("--compare", default="after")
    ask.add_argument("--format", choices=["text", "json", "html"], default="text")
    ask.add_argument(
        "--out", type=Path, help="Write a new file, refusing to overwrite existing work"
    )
    for cmd in (ask, web):
        cmd.add_argument(
            "--model",
            help="Optional locally installed Ollama model for intent selection",
        )
    commands.add_parser("check", help="Run bundled answer and refusal evaluations")
    args = parser.parse_args(
        argv or (["serve", "--open"] if len(sys.argv) == 1 and argv is None else None)
    )
    try:
        if args.command == "serve":
            from .server import serve

            if not 0 <= args.port <= 65535:
                raise ValueError("Port must be in the range 0..65535")
            serve(args.port, model=args.model, open_browser=args.open)
            return 0
        if args.command == "check":
            from .evaluation import evaluate

            rows = evaluate()
            for row in rows:
                print("PASS" if row["ok"] else "FAIL", row["id"], row["detail"])
            n = sum(r["ok"] for r in rows)
            print(f"{n}/{len(rows)} passed")
            return int(n != len(rows))
        if args.command != "ask":
            parser.print_help()
            return 0
        lang = args.lang or (
            "zh" if any("\u3400" <= c <= "\u9fff" for c in args.question) else "en"
        )
        result = investigate(
            args.question,
            case=args.case,
            lang=lang,
            text=read(args.input),
            audit=read(args.audit),
            source=read(args.pdf, True),
            baseline=args.baseline,
            compare=args.compare,
            as_of=args.as_of,
            model=args.model,
        )
        if args.format == "html":
            from .report import render

            body = render(result)
        elif args.format == "json":
            body = json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)
        else:
            status = "SYNTHETIC" if result["demo"] else "LOCAL INPUT"
            lines = [
                f"[{status} / {result['status']} / {result['planner']}]",
                result["title"],
                result["answer"],
            ]
            lines += [
                f"- {item['text']} [{item['cite']}]" for item in result["findings"]
            ]
            lines += [f"→ {item}" for item in result["next"]]
            if result["demo"] and result["case"] in PROMPTS:
                follow = PROMPTS[result["case"]]
                suggestion = next(
                    pair for pair in follow[1:] if args.question not in pair
                )
                lines.append(
                    ("可追问 · " + suggestion[0])
                    if lang == "zh"
                    else ("Try next · " + suggestion[1])
                )
            body = "\n".join(lines)
        if args.out:
            with args.out.open("x", encoding="utf-8", newline="\n") as f:
                f.write(body + "\n")
        else:
            print(body)
    except (OSError, ValueError, RecursionError) as exc:
        print(f"Fieldwork: {exc}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        return 0
    return 0


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
