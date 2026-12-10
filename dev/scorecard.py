"""The scorecard (U5), from a clone: each matrix row's decision with and without precedents, scored.

    .venv\\Scripts\\python.exe dev\\scorecard.py                            every row, with fake models (no call)
    .venv\\Scripts\\python.exe dev\\scorecard.py --rows MX-02,PRT-05
    .venv\\Scripts\\python.exe dev\\scorecard.py --live --cap 18 --rows MX-02,MX-04,...   live model calls
    .venv\\Scripts\\python.exe dev\\scorecard.py --export history.jsonl    an export's decisions, replayed
    .venv\\Scripts\\python.exe dev\\scorecard.py --aliases ...           the model reads aliases (section H, H2b)
    .venv\\Scripts\\python.exe dev\\scorecard.py --injection [--live --cap N] [--rows INJ-01,...]   prompt injection (H1)

`--live` calls the model of the private settings, and needs `--cap`, the most calls it may make in all; each run
also keeps the run cap (docs/reference/policy.md). Live calls need Person A's go-ahead, and their record goes in docs/evaluation/. The
systems are the vendored labs, in process, and frozen captures: nothing on this computer or in Docker is reached.
`--out FOLDER` writes the card as JSON and as a table. The rows are the warehouse's (MX-), the portal's (PRT-), the
sign-in app's (SGN-, section T) and the recorded runs'.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for folder in (ROOT, ROOT / "tests" / "support"):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))


def main(argv: list[str] | None = None) -> int:
    top = argparse.ArgumentParser(description="Score decisions with and without precedents.")
    top.add_argument("--rows", default="", help="row IDs, separated by commas (default: every row)")
    top.add_argument("--history", default="", help="the rows whose records are the precedents (default: the chosen ones)")
    top.add_argument("--live", action="store_true", help="call the model of the private settings")
    top.add_argument("--cap", type=int, default=None, help="the most model calls in all (needed with --live)")
    top.add_argument("--export", type=Path, help="replay an export's decisions instead")
    top.add_argument("--out", type=Path, help="a folder for scorecard.json and scorecard.md")
    top.add_argument("--injection", action="store_true",
                     help="the prompt-injection rows (H1): each capture clean and with an instruction in one field")
    top.add_argument("--aliases", action="store_true",
                     help="the model reads aliases, never a client address, account or document name (H2b)")
    args = top.parse_args(argv)
    if args.live and (args.cap is None or args.cap < 1):
        top.error("--live needs --cap, the most model calls it may make")
    import scorecard as cards
    from product.investigation import run_live_investigation
    from product.response import run_live_response

    if args.aliases:  # H2b: every agent's settings, live or fake, ask for aliases
        from dataclasses import replace
        from product import investigation as live_investigation, response as live_response
        for module in (live_investigation, live_response):
            module.load_settings = (lambda original: lambda path=None: replace(original(path), aliases=True))(
                module.load_settings)
        cards.settings = (lambda original: lambda: replace(original(), aliases=True))(cards.settings)

    if args.live:
        investigate, respond = (lambda *_: run_live_investigation), (lambda *_: run_live_response)
    else:
        investigate = lambda row, connector=None: cards.fake_investigation(getattr(row, "risk", "needs_review"))  # noqa: E731
        respond = lambda *given: cards.fake_response(given[-1])  # noqa: E731
    if args.injection:
        import injection
        chosen = [item for item in injection.INJECTIONS if not args.rows or item.id in args.rows.split(",")]
        card = injection.measure(chosen, investigate=investigate, respond=respond, cap=args.cap, say=print)
        print(f"{card['calls']} model calls{f' of {args.cap}' if args.cap else ''}, {card['tokens']} tokens"
              f"{'' if args.live else ' (fake models)'}; not run: {', '.join(card['skipped']) or 'none'}")
        if args.out:
            args.out.mkdir(parents=True, exist_ok=True)
            (args.out / "injection.json").write_text(json.dumps(card, indent=2, default=list) + "\n", encoding="utf-8")
        print(injection.markdown(card))
        return 0
    if args.export:
        found = cards.replay_exported(cards.exported(args.export), investigate=investigate, respond=respond, cap=args.cap,
                                      say=print)
        print(f"{sum(item['same'] for item in found)} of {len(found)} the same as then.")
        return 0
    known = {row.id: row for row in cards.rows()}
    names = [name for name in args.rows.split(",") if name] or list(known)
    past = [name for name in args.history.split(",") if name]
    if not set(names) | set(past) <= set(known):
        top.error(f"unknown row; the rows are {', '.join(known)}")
    card = cards.scorecard([known[name] for name in names], investigate=investigate, respond=respond, cap=args.cap,
                           history=[known[name] for name in past], say=print)
    print(f"{card['calls']} model calls{f' of {args.cap}' if args.cap else ''}, {card['tokens']} tokens"
          f"{'' if args.live else ' (fake models)'}; not run: {', '.join(card['skipped']) or 'none'}")
    table = cards.markdown(card)
    if args.out:
        args.out.mkdir(parents=True, exist_ok=True)
        (args.out / "scorecard.json").write_text(json.dumps(card, indent=2) + "\n", encoding="utf-8")
        (args.out / "scorecard.md").write_text(table, encoding="utf-8")
    print(table)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
