"""The `bounded-agent` command (plan tasks N8, O2a, Q1, Q2; decision D26).

    bounded-agent setup [--no-model]            the private folder, the model settings and key
    bounded-agent attach [LOCATION] [--yes]     attach Bounded Response to a system, guided (bounded_agent/attach.py);
                                                runs setup first on a computer it hasn't prepared; with no
                                                LOCATION, the projects whose labels say how they attach
    bounded-agent demo [attack|stop]            try it with no Docker: a synthetic sign-in app on loopback (USE-1)
    bounded-agent list                          the attached systems, their instances and their pin state
    bounded-agent start SYSTEM | stop SYSTEM    one system's instance, in the background
    bounded-agent stop --all | start --again    every running instance, then the same ones again (the installer
                                                does, around an upgrade)
    bounded-agent detach SYSTEM                 stop it and, after asking, remove its folders
    bounded-agent disable SYSTEM | enable SYSTEM its instance does nothing until you enable it again (Q21)
    bounded-agent autostart on|off SYSTEM       whether its instance starts when you log in
    bounded-agent identities SYSTEM             attach's step: the system's tokens and their override
    bounded-agent verify-system [SYSTEM]        attach's step: the system against the agent contract, read-only
    bounded-agent draft SYSTEM                  attach's step: a draft manifest from the system; never pinned
    bounded-agent review SYSTEM [--parts]       let it act: review the draft, pin it locally, give it its tokens
                                                (--details, --edit, --reviewer NAME)
    bounded-agent requests [SYSTEM] [--dismiss ID]  what waits for you in each running instance (Q20), and what
                                                expired unanswered
    bounded-agent approve ID [--yes]            approve one waiting request exactly, then its outcome
    bounded-agent reject ID [--reason TEXT]     reject one, with an optional reason
    bounded-agent undo ID                       ask for the undo of a verified control (then approve it)
    bounded-agent undo SYSTEM [EVENT-ID]        what can be undone or repaired there, or ask for one (Z2)
    bounded-agent choose SYSTEM [ACTION]        the other eligible options, or choose one (then approve it)
    bounded-agent analyze SYSTEM                start an analysis, then its outcome
    bounded-agent map SYSTEM                    map the system again
    bounded-agent mode SYSTEM [MODE]            its mode, or switch it
    bounded-agent watch SYSTEM [on|off]         whether its watch is on, or switch it
    bounded-agent relearn SYSTEM                learn the counters' rates again
    bounded-agent follow SYSTEM [--no-ask]      one line per stage of its loop; asks when a request waits
    bounded-agent status                        one line per attached system (Q22b)
    bounded-agent dashboard [--port N]          the hub: every attached system on one page (Q22a)
    bounded-agent check [SYSTEM] [--no-lab]     this computer's setup, printing no secret
    bounded-agent serve [SYSTEM] [--port N]     the dashboard and its MCP endpoint, on loopback, in this terminal
    bounded-agent version                       the version and the folders

The private folder follows `BRA_CONFIG_DIR` and the runtime folder `BRA_RUNTIME_DIR`
(product/paths.py); `--config-dir` and `--runtime-dir` set them for this run. A SYSTEM names an
attached system: its instance reads its settings from its own folder of the configuration and keeps
its runtime in its own folder (`BRA_SYSTEM`), so each system has its own instance (decision D22).
Nothing here calls a model, and nothing but an instance's own reads reaches a system before its
manifest is pinned; the one command attach may run that changes a project is the `docker compose
up` it printed, once the person says yes (D26, amended by Q7). The command was `bra` until v4.0.0.
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from typing import Callable, Sequence

from product import __version__, paths

PROG = "bounded-agent"


def serve(port: int) -> int:
    import server  # the dashboard and MCP server (server.py), loopback only

    server.main(["--port", str(port)])
    return 0


def folders(args: argparse.Namespace) -> None:
    """Point this run at the folders the options name, before any module reads them."""
    for option, variable in (("config_dir", paths.ENV), ("runtime_dir", paths.RUNTIME_ENV)):
        value = getattr(args, option, None)
        if value is not None:
            os.environ[variable] = str(Path(value).expanduser().resolve())
    system = getattr(args, "system", None)
    if system:
        if not paths.SYSTEM_NAME.fullmatch(system):
            raise SystemExit(f"{PROG}: a system is named by a short lowercase name, such as portal.")
        os.environ[paths.SYSTEM_ENV] = system


def folder_options(command: argparse.ArgumentParser, *, runtime: bool = True) -> None:
    command.add_argument("--config-dir", metavar="DIR",
                         help="the private folder (default: BRA_CONFIG_DIR, else ~/.bounded-response-conf)")
    if runtime:
        command.add_argument("--runtime-dir", metavar="DIR",
                             help="the store and journals (default: BRA_RUNTIME_DIR, else its system's or runtime/)")


def answers_option(command: argparse.ArgumentParser) -> None:
    command.add_argument("--answers", type=Path, metavar="FILE",
                         help="a JSON file of answers, for scripts: no question is asked (secrets only from files)")


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(prog=PROG, description="Bounded Response: install it, attach it to a "
                                                         "system, and run one instance per system.")
    commands = top.add_subparsers(dest="command", required=True, metavar="COMMAND")
    setting_up = commands.add_parser("setup", help="create the private folder and check this computer")
    setting_up.add_argument("--base-url", help="the base URL of the model's gateway or local server (asked when "
                                               "missing)")
    setting_up.add_argument("--model", help="the model name (asked when missing)")
    setting_up.add_argument("--key-file", type=Path,
                            help="copy the model key from this file instead of asking for it (never printed); a "
                                 "local server that needs no key takes none")
    setting_up.add_argument("--no-model", action="store_true",
                            help="no model for now: Bounded Response watches and flags but analyzes nothing")
    setting_up.add_argument("--offer-attach", action="store_true",
                            help="then offer to attach a running Compose project (the installer does, on a "
                                 "first install)")
    folder_options(setting_up, runtime=False)

    attaching = commands.add_parser("attach", help="attach Bounded Response to a system: a Compose project, its folder, or "
                                                   "a contract URL; or continue with an attached system")
    attaching.add_argument("location", nargs="?", help="a Compose project, a folder of one, a loopback contract URL, "
                                                       "or an attached system's name (default: choose a project)")
    attaching.add_argument("--name", help="the system's short name, when the system doesn't say it")
    attaching.add_argument("--port", type=int, help="the instance's loopback port (default: a free one from 8001)")
    attaching.add_argument("--container", action="store_true",
                           help="run Bounded Response as a container on the system's network instead of on this computer")
    attaching.add_argument("--yes", action="store_true",
                           help="ask nothing: take every default, and stop at a question that has none")
    data = attaching.add_mutually_exclusive_group()
    data.add_argument("--synthetic", dest="data", action="store_const", const="synthetic",
                      help="the system's data is synthetic: a lab, a test copy or a demo (REAL-1a)")
    data.add_argument("--real", dest="data", action="store_const", const="real",
                      help="the system is real: attach asks who owns it and records their consent (REAL-1a)")
    answers_option(attaching)
    folder_options(attaching, runtime=False)
    consenting = commands.add_parser("consent", help="whether a system's data is synthetic or real, its owner's consent, "
                                                     "and each step a real system earns (REAL-1)")
    consenting.add_argument("system")
    consenting.add_argument("action", nargs="?", default="show",
                            choices=["show", "record", "review", "automatic", "withdraw"])
    consenting.add_argument("kind", nargs="?", help="with automatic: the action kind (rate_limit or restrict_flow)")
    answers_option(consenting)
    folder_options(consenting, runtime=False)

    trying = commands.add_parser("demo", help="try it with no Docker: a synthetic sign-in app on loopback, attached "
                                              "with its shipped manifest (USE-1)")
    trying.add_argument("step", nargs="?", choices=["start", "attack", "stop"], default="start",
                        help="start it (the default), send failed sign-ins from a test client, or stop it and remove "
                             "what it wrote")
    folder_options(trying, runtime=False)

    commands.add_parser("list", help="the attached systems, their instances and their pin state")
    notifying = commands.add_parser("notify", help="send a fixed test email using private SMTP settings")
    notifying.add_argument("action", choices=["test", "status", "report"])
    notifying.add_argument("system")
    notifying.add_argument("cadence", nargs="?", choices=["daily", "weekly", "monthly"])
    notifying.add_argument("--current", action="store_true", help="daily report for the current UTC day so far")
    folder_options(notifying, runtime=False)
    for verb, text in (("start", "start a system's instance in the background"), ("stop", "stop a system's instance"),
                       ("identities", "make a system's tokens and the override that mounts them"),
                       ("review", "let a system's instance act: review its draft, pin it in the local lock, make its "
                                  "tokens"),
                       ("detach", "stop a system's instance and, after asking, remove its folders")):
        command = commands.add_parser(verb, help=text)
        command.add_argument("system", nargs="?" if verb in {"stop", "start"} else None)
        if verb == "stop":
            command.add_argument("--all", action="store_true",
                                 help="stop every attached system's running instance, and remember which (the installer does, "
                                      "before an upgrade)")
        if verb == "start":
            command.add_argument("--port", type=int)
            command.add_argument("--at-login", action="store_true",
                                 help="start each instance that starts at login (what the login entry runs)")
            command.add_argument("--again", action="store_true",
                                 help="start again the instances the last `stop --all` stopped (the installer does, "
                                      "after an upgrade)")
        if verb in {"detach", "review"}:
            answers_option(command)
        if verb == "review":
            command.add_argument("--parts", action="store_true",
                                 help="confirm each part of the draft in turn, instead of once for all")
            command.add_argument("--details", action="store_true",
                                 help="show every line of each part, instead of one summary line")
            command.add_argument("--edit", action="store_true",
                                 help="open the manifest and reference in an editor first")
            command.add_argument("--reviewer", metavar="NAME",
                                 help="the name the local lock records (default: this computer's user name)")
        folder_options(command, runtime=False)

    for verb, text in (("disable", "disable a system's instance in place: no scan, analysis or control"),
                       ("enable", "enable a disabled instance: it goes on from where it left off")):
        command = commands.add_parser(verb, help=text)
        command.add_argument("system")
        if verb == "disable":
            answers_option(command)
        folder_options(command, runtime=False)
    operating = commands.add_parser("operator", help="the operators who sign in to the dashboards and the hub, and their "
                                                    "roles (TRUST-1)")
    operating.add_argument("action", choices=["list", "add", "password", "local", "remove"])
    operating.add_argument("name", nargs="?")
    operating.add_argument("--role", choices=["viewer", "approver", "admin"])
    operating.add_argument("--local", action="store_true", help="the terminal acts as this operator")
    folder_options(operating, runtime=False)
    starting = commands.add_parser("autostart", help="whether a system's instance starts when you log in")
    starting.add_argument("switch", choices=["on", "off"])
    starting.add_argument("system")
    folder_options(starting, runtime=False)
    asking = commands.add_parser("requests", help="what waits for you in each running instance")
    asking.add_argument("system", nargs="?")
    asking.add_argument("--dismiss", metavar="ID", help="take one expired request off the list, or all of them")
    asking.add_argument("--details", action="store_true", help="the waiting proposal's whole comparison (with a system)")
    folder_options(asking, runtime=False)
    for verb, text in (("approve", "approve one waiting request exactly, then wait for its real outcome"),
                       ("reject", "reject one waiting request"),
                       ("undo", "ask for the undo of a verified control; it then waits for your approval")):
        command = commands.add_parser(verb, help=text)
        command.add_argument("action_id", metavar="ID", help="the request's action ID (OP-...), or an undo's (RBK-...)"
                             + ("; or a system's name, to list what can be undone there" if verb == "undo" else ""))
        if verb == "undo":
            command.add_argument("key", nargs="?", metavar="EVENT-ID", help="with a system's name: what to undo or repair")
        else:
            command.add_argument("--yes", action="store_true", help="answer without asking to confirm (for scripts)")
            answers_option(command)
        if verb == "reject":
            command.add_argument("--reason", help="why, in at most 300 characters: Bounded Response reads it as your note")
        if verb == "approve":  # OPT-7 (D74): a change with no undo takes one more acknowledgement
            command.add_argument("--no-undo", action="store_true",
                                 help="you understand that this change can't be undone (a change with no undo needs it)")
        folder_options(command, runtime=False)
    choosing = commands.add_parser("choose", help="the other eligible options of the proposal that waits, or choose one")
    choosing.add_argument("system")
    choosing.add_argument("action", nargs="?")
    choosing.add_argument("--target", help="which target, for an option the evidence names several for")
    folder_options(choosing, runtime=False)
    observing = commands.add_parser("observe", help="what is watched closer, waited for or escalated, or end one")
    observing.add_argument("system")
    observing.add_argument("--end", choices=("end_closer", "end_wait", "clear_escalation"))
    observing.add_argument("--incident", help="which escalation to clear (the newest by default)")
    folder_options(observing, runtime=False)
    analyzing = commands.add_parser("analyze", help="start an analysis now, then wait for how it ends")
    analyzing.add_argument("system")
    analyzing.add_argument("--no-wait", action="store_true", help="only start it")
    folder_options(analyzing, runtime=False)
    for verb, text in (("map", "map the system again, then wait for its draft"),
                       ("relearn", "learn the counters' rates again")):
        command = commands.add_parser(verb, help=text)
        command.add_argument("system")
        if verb == "map":
            command.add_argument("--show", action="store_true", help="only show its flows, functions and maps (D71)")
        command.add_argument("--yes", action="store_true", help="answer without asking to confirm (for scripts)")
        answers_option(command)
        folder_options(command, runtime=False)
    # D71 (DASH-6b): what only the page showed, read-only, from the same routes
    for verb, text, extra in (("incidents", "the incidents, or one with its timeline, steps and times", "incident"),
                              ("evidence", "the run's events as the watch last read them, or one", "event_id"),
                              ("audit", "the newest audit entries", None), ("usage", "the model use", None),
                              ("suggestions", "the policy suggestions from the decision history", None)):
        viewing = commands.add_parser(verb, help=text)
        viewing.add_argument("system")
        if extra:
            viewing.add_argument(extra, nargs="?")
        folder_options(viewing, runtime=False)
    reporting = commands.add_parser("report", help="an incident's report, as Markdown or JSON (the newest incident's "
                                                   "when none is named)")
    reporting.add_argument("system")
    reporting.add_argument("incident", nargs="?", metavar="INC-ID")
    reporting.add_argument("--json", action="store_true", help="JSON instead of Markdown")
    reporting.add_argument("--output", type=Path, metavar="FILE", help="write it to FILE instead of printing it")
    folder_options(reporting, runtime=False)
    marking = commands.add_parser("expected", help="mark a flag of the run's evidence as expected (it changes nothing by "
                                                   "itself), or list the marks and the baseline additions they suggest")
    marking.add_argument("system")
    marking.add_argument("event_id", nargs="?", metavar="EVENT-ID", help="the flagged event's ID")
    marking.add_argument("--reason", help="why it is normal, in at most 300 characters (asked when missing)")
    folder_options(marking, runtime=False)
    trending = commands.add_parser("trends", help="over days: flags by rule, how requests ended, the times, the "
                                                  "follow-ups and the model's use")
    trending.add_argument("system")
    trending.add_argument("--days", type=int, default=7, metavar="N", help="how many days, up to today (default: 7, "
                                                                            "at most 90)")
    folder_options(trending, runtime=False)
    drafting = commands.add_parser("policy", help="its policy's editable values, or a draft of them (review pins it)")
    drafting.add_argument("system")
    drafting.add_argument("--set", action="append", default=[], metavar="FIELD=VALUE",
                          help="a change for the draft, such as max_per_window=3 or protected.client=127.0.0.1")
    folder_options(drafting, runtime=False)
    moding = commands.add_parser("mode", help="an instance's mode, or switch it")
    moding.add_argument("system")
    moding.add_argument("mode", nargs="?", choices=["bounded", "approval", "observe"],
                        help="bounded (Bounded autonomy), approval (Approval only) or observe (Observe only)")
    moding.add_argument("--yes", action="store_true", help="answer without asking to confirm (for scripts)")
    answers_option(moding)
    folder_options(moding, runtime=False)
    notifying = commands.add_parser("notify", help="the notification channels an instance sends through, or a test "
                                                   "through each (FINAL-03)")
    notifying.add_argument("system")
    notifying.add_argument("test", nargs="?", choices=["test"], help="send one test notification through each channel")
    folder_options(notifying, runtime=False)
    watching = commands.add_parser("watch", help="whether an instance's watch is on, or switch it")
    watching.add_argument("system")
    watching.add_argument("switch", nargs="?", choices=["on", "off"])
    folder_options(watching, runtime=False)
    recalling = commands.add_parser("history", help="a system's decisions and what came of each, or export them")
    recalling.add_argument("system")
    recalling.add_argument("decision_id", nargs="?", metavar="DEC-ID", help="one decision's whole record")
    recalling.add_argument("--limit", type=int, default=20, metavar="N", help="how many to list (default: 20)")
    recalling.add_argument("--export", type=Path, metavar="FILE", help="write every record to FILE, as JSONL")
    recalling.add_argument("--captures", action="store_true",
                           help="with --export: also the kept captures, which hold the system's own events")
    recalling.add_argument("--reseal", action="store_true",
                           help="after you looked at a broken chain: begin a new one with the records as they are")
    recalling.add_argument("--yes", action="store_true", help="with --reseal: ask nothing")
    folder_options(recalling, runtime=False)
    statusing = commands.add_parser("status", help="one line per attached system")
    folder_options(statusing, runtime=False)
    hubbing = commands.add_parser("dashboard", help="the hub: one page for every attached system, in this terminal")
    hubbing.add_argument("--port", type=int, help="its loopback port (default: a free one from 8100)")
    folder_options(hubbing, runtime=False)
    following = commands.add_parser("follow", help="follow one instance's loop, and answer what waits")
    following.add_argument("system")
    following.add_argument("--no-ask", action="store_true", help="only print; never ask")
    following.add_argument("--steps", action="store_true", help="also each agent's steps, as trusted code records them")
    folder_options(following, runtime=False)

    checking = commands.add_parser("check", help="check this computer's setup; prints no secret")
    checking.add_argument("system", nargs="?", help="an attached system (default: the single-system settings)")
    checking.add_argument("--no-lab", action="store_true",
                          help="skip the connected system's live checks, before it is started")
    folder_options(checking)
    serving = commands.add_parser("serve", help="run an instance in this terminal: its dashboard and MCP endpoint")
    serving.add_argument("system", nargs="?", help="an attached system (default: the single-system settings)")
    serving.add_argument("--port", type=int, help="loopback HTTP port (default: the system's, else 8000)")
    folder_options(serving)
    verifying = commands.add_parser("verify-system", help="check a running system against the agent contract")
    verifying.add_argument("system", nargs="?", help="an attached system (default: the [contract] settings')")
    verifying.add_argument("--read-url")
    verifying.add_argument("--read-token-file")
    folder_options(verifying, runtime=False)
    drafting = commands.add_parser("draft", help="draft a manifest for a running system (never pinned)")
    drafting.add_argument("system", nargs="?", help="an attached system: the draft goes into its folder")
    drafting.add_argument("--read-url", help="or any system's loopback read URL: the draft goes into drafts/")
    drafting.add_argument("--read-token-file")
    answers_option(drafting)
    folder_options(drafting, runtime=False)
    commands.add_parser("version", help="print the version, the private folder, the runtime folder and the dependency lock")
    return top


def attached(name: str):
    from bounded_agent import systems

    record = systems.load(name)
    if record is None:
        raise SystemExit(f"{PROG}: {name} isn't attached (bounded-agent list; bounded-agent attach).")
    return record


def asker_for(args: argparse.Namespace):
    from bounded_agent.ask import Asker, load_answers

    try:
        answers = load_answers(getattr(args, "answers", None))
        if getattr(args, "data", None):  # attach --synthetic or --real (REAL-1a)
            answers["system_data"] = args.data
        return Asker(answers, assume_yes=bool(getattr(args, "yes", False)))
    except ValueError as error:
        raise SystemExit(f"{PROG}: {error}") from None


def lines_as_they_come() -> None:
    """Write each line as it is printed, when the output is a file or a pipe too (`follow ... > file`
    wrote nothing until it ended), and escape a character the file's encoding lacks instead of stopping."""
    for stream in (sys.stdout, sys.stderr):
        try:
            getattr(stream, "reconfigure")(line_buffering=True, errors="backslashreplace")
        except (AttributeError, ValueError, OSError):
            pass  # not a text stream of the interpreter's own


def main(argv: Sequence[str] | None = None) -> int:
    lines_as_they_come()
    args = parser().parse_args(argv)
    if args.command == "version":
        print(f"bounded-response-agent {__version__}")
        print(f"private folder: {paths.config_hint()}")
        print(f"runtime folder: {paths.runtime_hint()}")
        from bounded_agent import lockfile, release_key
        print(lockfile.summary())
        print(release_key.summary(__version__))
        return 0
    folders(args)
    command = args.command
    if command == "notify":
        from bounded_agent import notify
        if args.action == "report":
            return notify.report(args.system, args.cadence, current=args.current)
        if args.cadence is not None or args.current:
            print("A cadence is only valid with notify report.")
            return 1
        return notify.test(args.system) if args.action == "test" else notify.status(args.system)
    if command == "setup":
        from bounded_agent import firstrun
        return firstrun.main(base_url=args.base_url, model=args.model, key_file=args.key_file,
                             no_model=args.no_model, offer_attach=args.offer_attach)
    if command == "demo":
        from bounded_agent import demo
        steps: dict[str, Callable[[], int]] = {"start": demo.start, "attack": demo.attack, "stop": demo.stop}
        return steps[args.step]()
    if command == "attach":
        from bounded_agent import attach
        return attach.attach(args.location, asker_for(args), name=args.name, port=args.port, container=args.container)
    if command == "list":
        from bounded_agent import detach
        return detach.show()
    if command == "stop" and args.all:
        from bounded_agent import agents
        return agents.stop_all()
    if command == "start" and args.again:
        from bounded_agent import agents
        return agents.start_again()
    if command == "start" and args.at_login:
        from bounded_agent import autostart
        return autostart.start_all()
    if command in {"disable", "enable"}:
        from bounded_agent import pausing
        return pausing.disable(args.system, asker_for(args)) if command == "disable" else pausing.enable(args.system)
    if command == "consent":
        from bounded_agent import consent_command
        return consent_command.main(args.system, args.action, args.kind, asker_for(args))
    if command == "operator":
        from bounded_agent import operator_command
        return operator_command.main(args.action, args.name, args.role, args.local)
    if command == "autostart":
        from bounded_agent import autostart
        return autostart.set_for(args.system, args.switch == "on")
    if command in {"start", "stop"}:
        from bounded_agent import agents
        if not args.system:
            raise SystemExit(f"{PROG} {command}: name a system" + (", or give --all." if command == "stop" else "."))
        record = attached(args.system)
        state = agents.start(record, port=args.port) if command == "start" else agents.stop(record)
        print(f"{record.system}: {state.url if state.running else state.detail}")
        return 0 if state.running == (command == "start") else 1
    if command == "identities":
        from bounded_agent import attach
        attach.identities_step(attached(args.system), print)
        return 0
    if command == "detach":
        from bounded_agent import detach
        return detach.detach(args.system, asker_for(args))
    if command == "status":
        from bounded_agent import terminal
        return terminal.status()
    if command == "dashboard":
        from bounded_agent import hub
        try:
            return hub.main(args.port)
        except KeyboardInterrupt:
            return 0
    if command in {"requests", "approve", "reject", "undo", "follow"}:
        from bounded_agent import terminal
        if command == "requests":
            if args.details and args.system:
                from bounded_agent import terminal_views
                return terminal_views.details(args.system)
            return terminal.requests(args.system, dismiss=args.dismiss)
        if command == "approve":
            return terminal.approve(args.action_id, asker_for(args), no_undo=args.no_undo)
        if command == "reject":
            return terminal.reject(args.action_id, asker_for(args), reason=args.reason)
        if command == "undo":
            return terminal.undo(args.action_id, key=args.key)
        from bounded_agent.ask import Asker
        return terminal.follow(args.system, Asker(), ask=not args.no_ask, steps=args.steps)
    if command == "policy":
        from bounded_agent import terminal_views
        return terminal_views.policy(args.system, args.set)
    if command == "expected":
        from bounded_agent import terminal_views
        return terminal_views.expected(args.system, args.event_id, args.reason, asker=asker_for(args))
    if command == "trends":
        from bounded_agent import terminal_views
        return terminal_views.trends(args.system, args.days)
    if command == "report":
        from bounded_agent import terminal_views
        return terminal_views.report(args.system, args.incident, as_json=args.json, output=args.output)
    if command in {"incidents", "evidence", "audit", "usage", "suggestions"} or (command == "map" and args.show):
        from bounded_agent import terminal_views
        if command == "incidents":
            return terminal_views.incidents(args.system, args.incident)
        if command == "evidence":
            return terminal_views.evidence(args.system, args.event_id)
        return {"audit": terminal_views.audit, "usage": terminal_views.usage, "suggestions": terminal_views.suggestions,
                "map": terminal_views.map_show}[command](args.system)
    if command in {"mode", "choose", "analyze", "map", "watch", "relearn", "observe", "notify"}:
        from bounded_agent import terminal
        try:
            return {"mode": lambda: terminal.mode(args.system, args.mode, asker_for(args)),
                    "choose": lambda: terminal.choose(args.system, args.action, args.target),
                    "analyze": lambda: terminal.analyze(args.system, wait=not args.no_wait),
                    "observe": lambda: terminal.observe(args.system, args.end, args.incident),
                    "map": lambda: terminal.map_again(args.system, asker_for(args)),
                    "watch": lambda: terminal.watch(args.system, args.switch),
                    "notify": lambda: terminal.notify(args.system, args.test == "test"),
                    "relearn": lambda: terminal.relearn(args.system, asker_for(args))}[command]()
        except terminal.Unreachable as problem:
            print(problem)
            return 1
    if command == "history":
        from bounded_agent import history
        attached(args.system)
        if args.captures and args.export is None:
            raise SystemExit(f"{PROG} history: --captures goes with --export FILE.")
        if args.reseal:
            return history.reseal(args.system, asker_for(args))
        return history.history(args.system, args.decision_id, destination=args.export, with_captures=args.captures,
                               limit=max(1, args.limit))
    if command == "review":
        from bounded_agent import review
        return review.review(args.system, asker_for(args), parts=args.parts, details=args.details, edit=args.edit,
                             reviewer=args.reviewer)
    if command == "check":
        from bounded_agent import check_setup
        return check_setup.main(["--no-lab"] if args.no_lab else [])
    if command == "verify-system":
        if args.system and not args.read_url:
            from bounded_agent import attach
            return 0 if attach.check_step(attached(args.system), print) else 1
        from bounded_agent import verify_system
        return verify_system.main([*(["--read-url", args.read_url] if args.read_url else []),
                                   *(["--read-token-file", args.read_token_file] if args.read_token_file else []),
                                   *(["--system", args.system] if args.system else [])])
    if command == "draft":
        if args.system and not args.read_url:
            from bounded_agent import attach
            try:
                attach.manifest_step(attached(args.system), print, asker=asker_for(args))
            except (attach.Stop, ValueError) as error:
                print(error)
                return 1
            return 0
        if not args.read_url:
            raise SystemExit(f"{PROG} draft: name an attached system, or give --read-url.")
        from bounded_agent import draft
        return draft.main(["--read-url", args.read_url,
                           *(["--read-token-file", args.read_token_file] if args.read_token_file else []),
                           *(["--answers", str(args.answers)] if args.answers else [])])
    port = args.port
    if port is None:
        record = attached(args.system) if args.system else None
        port = record.port if record and record.port else 8000
    else:
        from bounded_agent import systems
        try:
            record = systems.load(args.system) if args.system else None
        except ValueError:
            record = None
    if record is not None and not os.environ.get(paths.START_ENV):
        from bounded_agent import why
        start = why.start_command(record)  # USE-2: shown where the system doesn't answer, never run
        if start:
            os.environ[paths.START_ENV] = start
    return serve(port)


if __name__ == "__main__":
    sys.exit(main())
