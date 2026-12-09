"""ruledrop - one manager for every AI coding agent's skill and rule files (Python port).

The same model as the npm package (github.com/CR-8/ruledrop): skills and sets come from
the community marketplace (github.com/CR-8/ruledrop-community); a project's skills.json
lists the agents it uses and the skills installed; every skill is kept once in
.ruledrop/skills/<name>.md and written to each agent the way that agent reads it - its
own file (Cursor, Kiro, VS Code, Zed, Trae, Void) or a marked block appended to a shared
file (CLAUDE.md, AGENTS.md, GEMINI.md, .windsurfrules, ...). Custom sets live in
skills.json; local skills are files you write in the store.

    import ruledrop
    ruledrop.init(".")                      # detect agents, write skills.json
    ruledrop.install("code-review", ".")
    ruledrop.install_set("frontend", ".")
    ruledrop.create_set(".", "mine", ["code-review", "git-workflow"])
    ruledrop.install_set("mine", ".")       # custom sets install like community ones
    ruledrop.save_local_skill(".", "house-style", "# House style\\n...")
    ruledrop.install("house-style", ".")    # a local skill installs like a community one
    ruledrop.remove("code-review", ".")

Differences from the npm package, all deliberate: names are checked (no path or URL
tricks through a skill name), reinstalling replaces a marked block instead of adding a
second one, and the functions return results and raise RuledropError instead of printing.
"""

from __future__ import annotations

import datetime
import json
import os
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

__version__ = "1.1.11"
__all__ = [
    "BASE_URL", "ADAPTERS", "RuledropError", "detect", "init", "install", "install_set",
    "remove", "installed", "create_set", "delete_set", "custom_sets", "local_skills",
    "save_local_skill", "delete_local_skill", "fetch_skill", "fetch_skill_list",
    "fetch_set", "fetch_set_list", "read_registry", "write_registry",
]

BASE_URL = "https://raw.githubusercontent.com/CR-8/ruledrop-community/main"
REGISTRY_FILE = "skills.json"
STORE_DIR = Path(".ruledrop") / "skills"
NAME_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,63}$")
TIMEOUT = 20


class RuledropError(Exception):
    """Anything ruledrop refuses or could not do, with a message fit for a person."""


def check_name(name: str, what: str = "skill") -> str:
    name = (name or "").strip()
    if not NAME_RE.match(name) or ".." in name:
        raise RuledropError(f"'{name}' is not a valid {what} name - use lowercase letters, "
                            f"digits, '-', '_' or '.'")
    return name


# --- marketplace -----------------------------------------------------------------------

def skill_url(name: str) -> str:
    return f"{BASE_URL}/skills/{check_name(name)}/skill.md"


def meta_url(name: str) -> str:
    return f"{BASE_URL}/skills/{check_name(name)}/meta.json"


def set_url(name: str) -> str:
    return f"{BASE_URL}/sets/{check_name(name, 'set')}/set.json"


def index_url() -> str:
    return f"{BASE_URL}/index.json"


def _get(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": f"ruledrop-python/{__version__}"})
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT) as response:
            return response.read()
    except urllib.error.HTTPError as exc:
        raise RuledropError(f"HTTP {exc.code} from {url}") from None
    except (urllib.error.URLError, OSError) as exc:
        raise RuledropError(f"could not reach the marketplace: {exc}") from None


def _json(url: str):
    try:
        return json.loads(_get(url).decode("utf-8"))
    except ValueError:
        raise RuledropError(f"{url} did not return JSON") from None


def validate_meta(meta) -> bool:
    if not isinstance(meta, dict):
        raise RuledropError("meta must be an object")
    for key in ("name", "description"):
        if not isinstance(meta.get(key), str):
            raise RuledropError(f'meta field "{key}" must be a string')
    for key in ("tags", "compatibleIDEs"):
        value = meta.get(key)
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            raise RuledropError(f'meta field "{key}" must be an array of strings')
    return True


def validate_set(data) -> bool:
    if not isinstance(data, dict):
        raise RuledropError("set must be an object")
    for key in ("name", "description"):
        if not isinstance(data.get(key), str):
            raise RuledropError(f'set field "{key}" must be a string')
    skills = data.get("skills")
    if not isinstance(skills, list) or not all(isinstance(s, str) for s in skills):
        raise RuledropError('set field "skills" must be an array of strings')
    return True


_INDEX: dict = {}


def fetch_index(max_age: float = 300.0) -> dict:
    """The marketplace index, kept for a few minutes so browsing stays quick."""
    if not _INDEX or time.time() - _INDEX["at"] > max_age:
        data = _json(index_url())
        if not isinstance(data, dict):
            raise RuledropError("the marketplace index is not an object")
        _INDEX.update(data=data, at=time.time())
    return _INDEX["data"]


def fetch_skill_list() -> list:
    return [s for s in fetch_index().get("skills") or [] if isinstance(s, dict)]


def fetch_set_list() -> list:
    return [s for s in fetch_index().get("sets") or [] if isinstance(s, dict)]


def fetch_skill(name: str) -> tuple[dict, str]:
    """(meta, markdown) for a community skill."""
    meta = _json(meta_url(name))
    validate_meta(meta)
    return meta, _get(skill_url(name)).decode("utf-8")


def fetch_set(name: str) -> dict:
    data = _json(set_url(name))
    validate_set(data)
    return data


# --- registry ---------------------------------------------------------------------------

def registry_path(root) -> Path:
    return Path(root) / REGISTRY_FILE


def registry_exists(root) -> bool:
    return registry_path(root).exists()


def read_registry(root) -> dict | None:
    path = registry_path(root)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text("utf-8"))
    except ValueError as exc:
        raise RuledropError(f"{path} is not valid JSON: {exc}") from None
    data.setdefault("detectedIDEs", [])
    data.setdefault("installedSkills", [])
    return data


def write_registry(root, registry: dict) -> None:
    """Atomic: a temp file, then a rename."""
    path = registry_path(root)
    tmp = path.with_name(REGISTRY_FILE + ".tmp")
    tmp.write_text(json.dumps(registry, indent=2), "utf-8")
    os.replace(tmp, path)


def _need_registry(root) -> dict:
    registry = read_registry(root)
    if registry is None:
        raise RuledropError("no skills.json here - run `ruledrop init` first")
    return registry


# --- agents -----------------------------------------------------------------------------

@dataclass(frozen=True)
class Adapter:
    key: str
    label: str
    marker: str          # what detection looks for
    marker_is_dir: bool
    target: str          # where a skill goes; {name} for one file per skill
    append: bool         # a marked block in a shared file, rather than its own file

    def path(self, root, name: str) -> Path:
        return Path(root).joinpath(*self.target.format(name=name).split("/"))


ADAPTERS = {a.key: a for a in (
    Adapter("cursor", "Cursor", ".cursor", True, ".cursor/rules/{name}.mdc", False),
    Adapter("kiro", "Kiro", ".kiro", True, ".kiro/steering/{name}.md", False),
    Adapter("vscode", "VS Code", ".vscode", True, ".vscode/instructions/{name}.instructions.md",
            False),
    Adapter("zed", "Zed", ".zed", True, ".zed/rules/{name}.md", False),
    Adapter("trae", "Trae", ".trae", True, ".trae/rules/{name}.md", False),
    Adapter("void", "Void", ".void", True, ".void/rules/{name}.md", False),
    Adapter("antigravity", "Antigravity", ".antigravity", True, ".antigravity/rules.md", True),
    Adapter("windsurf", "Windsurf", ".windsurfrules", False, ".windsurfrules", True),
    Adapter("claudeCode", "Claude Code", "CLAUDE.md", False, "CLAUDE.md", True),
    Adapter("githubCopilot", "GitHub Copilot", ".github/copilot-instructions.md", False,
            ".github/copilot-instructions.md", True),
    Adapter("cline", "Cline", ".clinerules", False, ".clinerules", True),
    Adapter("geminiCli", "Gemini CLI", "GEMINI.md", False, "GEMINI.md", True),
    Adapter("codex", "Codex CLI", "AGENTS.md", False, "AGENTS.md", True),
    Adapter("warp", "Warp", ".warp", True, ".warp/rules.md", True),
    Adapter("continue", "Continue", ".continue", True, ".continue/rules.md", True),
    Adapter("aider", "Aider", ".aider.conf.md", False, ".aider.conf.md", True),
    Adapter("opencode", "OpenCode", "OPENCODE.md", False, "OPENCODE.md", True),
)}


def detect(root) -> dict:
    """Which agents this project already has a config file or folder for."""
    return {key: Path(root).joinpath(*a.marker.split("/")).exists()
            for key, a in ADAPTERS.items()}


def scaffold(key: str, root) -> None:
    """Create an agent's marker so it is detected from now on."""
    a = ADAPTERS[key]
    target = Path(root).joinpath(*a.marker.split("/"))
    if a.marker_is_dir:
        target.mkdir(parents=True, exist_ok=True)
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            target.write_text("", "utf-8")


def make_block(name: str, content: str) -> str:
    return f"<!-- ruledrop:{name}:start -->\n{content}\n<!-- ruledrop:{name}:end -->"


def _block_re(name: str):
    n = re.escape(name)
    return re.compile(rf"\n?<!-- ruledrop:{n}:start -->\n[\s\S]*?\n<!-- ruledrop:{n}:end -->\n?")


def remove_block(path: Path, name: str) -> None:
    if path.exists():
        path.write_text(_block_re(name).sub("", path.read_text("utf-8")), "utf-8")


def append_block(path: Path, name: str, content: str) -> None:
    """Add the skill's block, replacing one already there (the npm package adds a second)."""
    remove_block(path, name)
    existing = path.read_text("utf-8") if path.exists() else ""
    sep = "\n" if existing and not existing.endswith("\n") else ""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(existing + sep + make_block(name, content), "utf-8")


def write_to(key: str, name: str, content: str, root) -> None:
    a, path = ADAPTERS[key], ADAPTERS[key].path(root, name)
    if a.append:
        append_block(path, name, content)
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, "utf-8")


def erase_from(key: str, name: str, root) -> None:
    a, path = ADAPTERS[key], ADAPTERS[key].path(root, name)
    if a.append:
        remove_block(path, name)
    else:
        path.unlink(missing_ok=True)


# --- the store: every skill once, and your own ------------------------------------------

def store_path(root, name: str) -> Path:
    return Path(root) / STORE_DIR / f"{check_name(name)}.md"


def local_skills(root) -> list[dict]:
    """[{name, content}] for every skill in .ruledrop/skills/ - installed or your own."""
    folder = Path(root) / STORE_DIR
    if not folder.is_dir():
        return []
    return [{"name": p.stem, "content": p.read_text("utf-8")}
            for p in sorted(folder.glob("*.md"))]


def save_local_skill(root, name: str, content: str) -> str:
    """Create or update a skill of your own. Returns the name it was saved under."""
    safe = re.sub(r"[^a-z0-9._-]", "-", (name or "").strip().lower()).strip("-.")
    path = store_path(root, safe)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content or "", "utf-8")
    return safe


def delete_local_skill(root, name: str) -> None:
    path = store_path(root, name)
    if not path.exists():
        raise RuledropError(f"no local skill '{name}'")
    path.unlink()


# --- commands ---------------------------------------------------------------------------

def init(root, ides=None, default: str = "vscode", force: bool = True) -> dict:
    """Write skills.json with the agents found here. With none found, `ides` (or `default`)
    are scaffolded so they are found next time."""
    if registry_exists(root) and not force:
        raise RuledropError("skills.json already exists")
    found = [k for k, present in detect(root).items() if present]
    if not found:
        found = [k for k in (ides or [default]) if k in ADAPTERS]
        if not found:
            raise RuledropError(f"unknown agents - known: {', '.join(ADAPTERS)}")
        for key in found:
            scaffold(key, root)
    previous = read_registry(root) or {}
    registry = {**previous, "detectedIDEs": found,
                "installedSkills": previous.get("installedSkills", [])}
    write_registry(root, registry)
    return registry


def installed(root) -> list[dict]:
    return list((read_registry(root) or {}).get("installedSkills", []))


def install(name: str, root, force: bool = False, content: str | None = None) -> str:
    """Install a skill into every detected agent. A skill already in the store (one you
    wrote) installs from there; otherwise it is fetched from the marketplace."""
    name = check_name(name)
    registry = _need_registry(root)
    entry = next((s for s in registry["installedSkills"] if s.get("name") == name), None)
    if entry and not force:
        raise RuledropError(f"'{name}' is already installed - force=True reinstalls it")
    source = "local"
    if content is None:
        local = store_path(root, name)
        if local.exists() and (entry is None or entry.get("sourceUrl") == "local"):
            content = local.read_text("utf-8")         # one of yours
        else:
            meta, content = fetch_skill(name)          # nothing written until this worked
            source = meta.get("sourceUrl") or skill_url(name)
    store = store_path(root, name)
    store.parent.mkdir(parents=True, exist_ok=True)
    store.write_text(content, "utf-8")
    for key in registry["detectedIDEs"]:
        if key in ADAPTERS:
            write_to(key, name, content, root)
    registry["installedSkills"] = [s for s in registry["installedSkills"]
                                   if s.get("name") != name] + [{
        "name": name, "sourceUrl": source,
        "installedAt": datetime.datetime.now(datetime.timezone.utc)
        .isoformat(timespec="milliseconds").replace("+00:00", "Z")}]
    write_registry(root, registry)
    return name


def remove(name: str, root) -> str:
    name = check_name(name)
    registry = _need_registry(root)
    if not any(s.get("name") == name for s in registry["installedSkills"]):
        raise RuledropError(f"'{name}' is not installed")
    for key in registry["detectedIDEs"]:
        if key in ADAPTERS:
            erase_from(key, name, root)
    store_path(root, name).unlink(missing_ok=True)
    registry["installedSkills"] = [s for s in registry["installedSkills"]
                                   if s.get("name") != name]
    write_registry(root, registry)
    return name


def custom_sets(root) -> dict:
    return dict((read_registry(root) or {}).get("sets") or {})


def create_set(root, name: str, skills: list) -> dict:
    name = check_name(name, "set")
    registry = _need_registry(root)
    sets = registry.get("sets") or {}
    if name in sets:
        raise RuledropError(f"set '{name}' already exists")
    sets[name] = {"skills": [check_name(s) for s in skills], "custom": True,
                  "createdAt": datetime.datetime.now(datetime.timezone.utc)
                  .isoformat(timespec="milliseconds").replace("+00:00", "Z")}
    write_registry(root, {**registry, "sets": sets})
    return sets[name]


def delete_set(root, name: str) -> None:
    registry = _need_registry(root)
    sets = registry.get("sets") or {}
    if name not in sets:
        raise RuledropError(f"no custom set '{name}'")
    del sets[name]
    write_registry(root, {**registry, "sets": sets})


def install_set(name: str, root, force: bool = False) -> dict:
    """Install every skill of a set - your custom set by that name, else the community one.
    Returns {"installed": [...], "present": [...], "failed": {name: why}}."""
    name = check_name(name, "set")
    registry = _need_registry(root)
    mine = (registry.get("sets") or {}).get(name)
    skills = mine["skills"] if mine else fetch_set(name)["skills"]
    before = {s.get("name") for s in registry["installedSkills"]}
    result = {"installed": [], "present": [], "failed": {}}
    for skill in skills:
        if skill in before and not force:
            result["present"].append(skill)
            continue
        try:
            install(skill, root, force=force)
            result["installed"].append(skill)
        except RuledropError as exc:
            result["failed"][skill] = str(exc)
    return result
