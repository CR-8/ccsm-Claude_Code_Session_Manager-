"""ruledrop's command line - the npm CLI's commands, plus listing and sets.

    python -m ruledrop init [--ide claudeCode --ide codex] [--force]
    python -m ruledrop install <name> [--force]
    python -m ruledrop install-set <name> [--force]
    python -m ruledrop remove <name>
    python -m ruledrop list                 installed skills
    python -m ruledrop search [words]       the marketplace
    python -m ruledrop show <name>          a skill's description and text
    python -m ruledrop sets                 community and custom sets
    python -m ruledrop set-create <name> <skill>...
    python -m ruledrop set-delete <name>
    python -m ruledrop local [list | new <name> <file> | delete <name>]
    python -m ruledrop dashboard            browse and manage it all in the terminal
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import (ADAPTERS, RuledropError, create_set, custom_sets, delete_local_skill,
               delete_set, detect, fetch_set_list, fetch_skill, fetch_skill_list, init,
               install, install_set, installed, local_skills, registry_exists, remove,
               save_local_skill)


def _ask(question: str) -> str:
    try:
        return input(question)
    except EOFError:
        return ""


def cmd_init(args) -> None:
    root = Path.cwd()
    if registry_exists(root) and not args.force and \
            _ask("skills.json already exists. Overwrite? (y/N): ").lower() != "y":
        print("Aborted.", file=sys.stderr)
        return
    ides = args.ide
    if not ides and not any(detect(root).values()) and sys.stdin.isatty():
        keys = list(ADAPTERS)
        print("\nNo agents detected. Which one would you like to set up?\n")
        for i, key in enumerate(keys, 1):
            print(f"  {i}) {ADAPTERS[key].label}")
        answer = _ask("\nEnter number: ")
        ides = [keys[int(answer) - 1]] if answer.isdigit() and 0 < int(answer) <= len(keys) \
            else ["vscode"]
    registry = init(root, ides=ides)
    print("Agents: " + ", ".join(ADAPTERS[k].label for k in registry["detectedIDEs"]))


def cmd_install(args) -> None:
    print(f"Installed skill: {install(args.name, Path.cwd(), force=args.force)}")


def cmd_install_set(args) -> None:
    result = install_set(args.name, Path.cwd(), force=args.force)
    for skill, why in result["failed"].items():
        print(f"{skill}: {why}", file=sys.stderr)
    print(f"Installed {len(result['installed'])} skill(s), {len(result['present'])} already "
          f"present, {len(result['failed'])} failed.")


def cmd_remove(args) -> None:
    print(f"Removed skill: {remove(args.name, Path.cwd())}")


def cmd_list(_args) -> None:
    for s in installed(Path.cwd()):
        print(f"{s['name']:<28} {s.get('installedAt', '')[:10]}  {s.get('sourceUrl', '')}")


def cmd_search(args) -> None:
    words = [w.lower() for w in args.words]
    for s in fetch_skill_list():
        hay = " ".join([s.get("name", ""), s.get("description", ""), *s.get("tags", [])]).lower()
        if all(w in hay for w in words):
            print(f"{s['name']:<28} {s.get('description', '')[:90]}")


def cmd_show(args) -> None:
    meta, content = fetch_skill(args.name)
    print(f"# {meta['name']}\n{meta['description']}\ntags: {', '.join(meta['tags'])}\n")
    print(content)


def cmd_sets(_args) -> None:
    for s in fetch_set_list():
        print(f"{s['name']:<22} {', '.join(s.get('skills', []))}")
    for name, s in custom_sets(Path.cwd()).items():
        print(f"{name:<22} {', '.join(s.get('skills', []))}  (custom)")


def cmd_set_create(args) -> None:
    create_set(Path.cwd(), args.name, args.skills)
    print(f"Created set: {args.name}")


def cmd_set_delete(args) -> None:
    delete_set(Path.cwd(), args.name)
    print(f"Deleted set: {args.name}")


def cmd_local(args) -> None:
    root = Path.cwd()
    if args.action == "new":
        text = Path(args.file).read_text("utf-8") if args.file else ""
        print(f"Saved local skill: {save_local_skill(root, args.name, text)}")
    elif args.action == "delete":
        delete_local_skill(root, args.name)
        print(f"Deleted local skill: {args.name}")
    else:
        for s in local_skills(root):
            print(s["name"])


def cmd_dashboard(_args) -> None:
    from .dashboard import run
    run(Path.cwd())


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="ruledrop",
                                     description="Ruledrop - AI skill manager")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("init", help="detect agents and write skills.json")
    p.add_argument("--ide", action="append", choices=list(ADAPTERS))
    p.add_argument("--force", action="store_true")
    p.set_defaults(run=cmd_init)
    for name, fn, helptext in (("install", cmd_install, "install a skill"),
                               ("install-set", cmd_install_set, "install every skill in a set")):
        p = sub.add_parser(name, help=helptext)
        p.add_argument("name")
        p.add_argument("--force", action="store_true")
        p.set_defaults(run=fn)
    p = sub.add_parser("remove", help="remove an installed skill")
    p.add_argument("name")
    p.set_defaults(run=cmd_remove)
    sub.add_parser("list", help="installed skills").set_defaults(run=cmd_list)
    p = sub.add_parser("search", help="search the marketplace")
    p.add_argument("words", nargs="*")
    p.set_defaults(run=cmd_search)
    p = sub.add_parser("show", help="a skill's text")
    p.add_argument("name")
    p.set_defaults(run=cmd_show)
    sub.add_parser("sets", help="community and custom sets").set_defaults(run=cmd_sets)
    p = sub.add_parser("set-create", help="make a custom set")
    p.add_argument("name")
    p.add_argument("skills", nargs="+")
    p.set_defaults(run=cmd_set_create)
    p = sub.add_parser("set-delete", help="delete a custom set")
    p.add_argument("name")
    p.set_defaults(run=cmd_set_delete)
    p = sub.add_parser("local", help="your own skills")
    p.add_argument("action", nargs="?", choices=["list", "new", "delete"], default="list")
    p.add_argument("name", nargs="?")
    p.add_argument("file", nargs="?")
    p.set_defaults(run=cmd_local)
    sub.add_parser("dashboard", help="browse and manage skills in the terminal") \
        .set_defaults(run=cmd_dashboard)
    args = parser.parse_args(argv)
    if args.command == "local" and args.action in ("new", "delete") and not args.name:
        parser.error(f"local {args.action} needs a name")
    try:
        args.run(args)
    except RuledropError as exc:
        print(f"ruledrop: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
