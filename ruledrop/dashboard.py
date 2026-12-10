"""The ruledrop dashboard, in the terminal: the npm package's web dashboard as a Textual
screen. Marketplace, Sets, Installed and My skills tabs; a preview beside each list;
your own skills edited in place. Runs alone (`python -m ruledrop dashboard`) or inside an
app that pushes SkillsScreen (ccsm does).
"""

from __future__ import annotations

from pathlib import Path

from rich.text import Text
from textual import on, work
from textual.app import App
from textual.binding import Binding
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen, Screen
from textual.widgets import (Input, Label, Markdown, OptionList, Static, TabbedContent,
                             TabPane, TextArea)
from textual.widgets.option_list import Option

from . import (ADAPTERS, RuledropError, create_set, custom_sets, delete_local_skill,
               delete_set, detect, fetch_set_list, fetch_skill, fetch_skill_list, init,
               install, install_set, installed, local_skills, read_registry, remove,
               save_local_skill)

HINTS = {
    "market": "i install · / filter · r refresh · esc close",
    "sets": "i install set · n new custom set · d delete custom set · esc close",
    "installed": "x remove · i reinstall · esc close",
    "mine": "n new · ctrl+s save · i install into your agents · d delete · esc close",
}


class Prompt(ModalScreen[str]):
    BINDINGS = [Binding("escape", "dismiss('')", "cancel")]

    def __init__(self, question: str, value: str = "") -> None:
        super().__init__()
        self.question, self.value = question, value

    def compose(self):
        with Vertical(id="rd-prompt"):
            yield Label(self.question)
            yield Input(value=self.value)

    def on_input_submitted(self, event: Input.Submitted) -> None:
        self.dismiss(event.value.strip())


class SkillsScreen(Screen):
    """Every skill and set, and what this project has installed."""

    CSS = """
    SkillsScreen { background: $background; }
    #rd-head { height: 1; padding: 0 2; margin-top: 1; }
    #rd-hint { height: 1; padding: 0 2; color: $text-muted; }
    TabbedContent { height: 1fr; }
    .rd-list { width: 44; height: 1fr; border-right: solid $panel-lighten-1; }
    .rd-view { width: 1fr; height: 1fr; padding: 0 2; }
    #rd-filter { margin: 0 1; }
    #l-edit { height: 1fr; }
    Prompt { align: center middle; }
    #rd-prompt { width: 70; height: auto; border: round $accent; background: $surface;
                 padding: 1 2; }
    """
    BINDINGS = [Binding("escape", "close", "close"), Binding("i", "install", "install"),
                Binding("x", "remove", "remove"), Binding("d", "delete", "delete"),
                Binding("n", "new", "new"), Binding("r", "refresh", "refresh"),
                Binding("ctrl+s", "save", "save", priority=True),
                Binding("slash", "filter", "filter")]

    def __init__(self, root, default_ides=None) -> None:
        super().__init__()
        self.root, self.default_ides = Path(root), list(default_ides or [])
        self.market: list = []
        self.sets: list = []
        self.contents: dict = {}
        self.editing: str | None = None     # the skill whose text is in the editor

    def compose(self):
        yield Static(id="rd-head")
        with TabbedContent(id="rd-tabs", initial="market"):
            with TabPane("Marketplace", id="market"):
                with Horizontal():
                    with Vertical(classes="rd-list"):
                        yield Input(placeholder="filter skills", id="rd-filter")
                        yield OptionList(id="m-list")
                    with VerticalScroll(classes="rd-view"):
                        yield Markdown(id="m-view")
            with TabPane("Sets", id="sets"):
                with Horizontal():
                    yield OptionList(id="s-list", classes="rd-list")
                    with VerticalScroll(classes="rd-view"):
                        yield Markdown(id="s-view")
            with TabPane("Installed", id="installed"):
                with Horizontal():
                    yield OptionList(id="i-list", classes="rd-list")
                    with VerticalScroll(classes="rd-view"):
                        yield Markdown(id="i-view")
            with TabPane("My skills", id="mine"):
                with Horizontal():
                    yield OptionList(id="l-list", classes="rd-list")
                    yield TextArea(id="l-edit", classes="rd-view")
        yield Static(id="rd-hint")

    def on_mount(self) -> None:
        self.refresh_local()
        self.load_market()

    # -- data

    @property
    def tab(self) -> str:
        return self.query_one("#rd-tabs", TabbedContent).active or "market"

    def refresh_local(self, select: str | None = None) -> None:
        registry = read_registry(self.root)
        agents = ", ".join(ADAPTERS[k].label for k in (registry or {}).get("detectedIDEs", [])
                           if k in ADAPTERS)
        head = Text("ruledrop", "bold") + Text(f"  ·  {self.root.name}  ·  ", "dim")
        head += Text(agents or "not set up - press i on any skill to set this project up",
                     "dim")
        self.query_one("#rd-head", Static).update(head)
        mine = installed(self.root)
        self._fill("#i-list", [(s["name"], s["name"]) for s in mine],
                   "Nothing installed yet.", keep=self.selected("#i-list"))
        names = {s["name"] for s in mine}
        local = local_skills(self.root)
        self.contents.update({s["name"]: s["content"] for s in local})
        self._fill("#l-list", [(s["name"], s["name"] + ("  ✓" if s["name"] in names else ""))
                               for s in local], "No skills of your own yet - press n.",
                   keep=select or self.editing)
        self.fill_sets()
        self.query_one("#rd-hint", Static).update(HINTS[self.tab])

    def fill_sets(self) -> None:
        rows = [(f"set:{s['name']}", f"{s['name']}  ({len(s.get('skills', []))})")
                for s in self.sets]
        rows += [(f"mine:{n}", f"{n}  ({len(s.get('skills', []))}) · custom")
                 for n, s in custom_sets(self.root).items()]
        self._fill("#s-list", rows, "Loading sets…")

    def fill_market(self, needle: str = "") -> None:
        needle = needle.lower()
        rows = [(s["name"], s["name"]) for s in self.market
                if needle in " ".join([s["name"], s.get("description", ""),
                                       *s.get("tags", [])]).lower()]
        self._fill("#m-list", rows, "Loading the marketplace…" if not self.market
                   else "No skill matches.")

    def _fill(self, selector: str, rows: list, empty: str, keep: str | None = None) -> None:
        box = self.query_one(selector, OptionList)
        box.clear_options()
        rows = list(dict(rows).items())     # a name listed twice would be a DuplicateID
        if rows:
            box.add_options([Option(label, id=key) for key, label in rows])
            keys = [key for key, _ in rows]
            box.highlighted = keys.index(keep) if keep in keys else 0
        else:
            box.add_option(Option(Text(empty, "dim"), disabled=True))

    @work(thread=True, exclusive=True, group="market")
    def load_market(self) -> None:
        try:
            market, sets = fetch_skill_list(), fetch_set_list()
        except RuledropError as exc:
            self.app.call_from_thread(self.notify, str(exc), severity="error")
            return
        self.app.call_from_thread(self._loaded, market, sets)

    def _loaded(self, market: list, sets: list) -> None:
        self.market, self.sets = market, sets
        self.fill_market(self.query_one("#rd-filter", Input).value)
        self.fill_sets()

    # -- previews

    @on(TabbedContent.TabActivated)
    def tab_changed(self) -> None:
        self.query_one("#rd-hint", Static).update(HINTS[self.tab])

    @on(Input.Changed, "#rd-filter")
    def filtered(self, event: Input.Changed) -> None:
        self.fill_market(event.value)

    @on(OptionList.OptionHighlighted)
    def highlighted(self, event: OptionList.OptionHighlighted) -> None:
        key, box = event.option.id, event.option_list.id
        if not key:
            return
        if box == "m-list":
            meta = next((s for s in self.market if s["name"] == key), {})
            self.query_one("#m-view", Markdown).update(
                f"# {key}\n\n{meta.get('description', '')}\n\n"
                f"`{'` `'.join(meta.get('tags', []))}`\n\n*loading the skill…*")
            self.preview(key, "#m-view", meta)
        elif box == "s-list":
            kind, name = key.split(":", 1)
            data = custom_sets(self.root).get(name) if kind == "mine" else \
                next((s for s in self.sets if s["name"] == name), {})
            skills = "\n".join(f"- `{s}`" for s in (data or {}).get("skills", []))
            self.query_one("#s-view", Markdown).update(
                f"# {name}\n\n{(data or {}).get('description', 'Your set.')}\n\n{skills}")
        elif box == "i-list":
            path = self.root / ".ruledrop" / "skills" / f"{key}.md"
            body = path.read_text("utf-8") if path.exists() else "*not in the store*"
            self.query_one("#i-view", Markdown).update(body)
        elif box == "l-list":
            self.editing = key
            self.query_one("#l-edit", TextArea).text = self.contents.get(key, "")

    @work(thread=True, exclusive=True, group="preview")
    def preview(self, name: str, selector: str, meta: dict) -> None:
        try:
            _, content = fetch_skill(name)
        except RuledropError as exc:
            content = f"*{exc}*"
        self.app.call_from_thread(self.query_one(selector, Markdown).update, content)

    # -- actions

    def selected(self, selector: str) -> str | None:
        box = self.query_one(selector, OptionList)
        if box.highlighted is None or not box.option_count:
            return None
        return box.get_option_at_index(box.highlighted).id

    def ensure_registry(self) -> None:
        if read_registry(self.root) is None:
            found = any(detect(self.root).values())
            init(self.root, ides=None if found else (self.default_ides or None))

    @work(thread=True, exclusive=True, group="act")
    def run_job(self, job, done: str) -> None:
        try:
            self.ensure_registry()
            result = job()
        except RuledropError as exc:
            self.app.call_from_thread(self.notify, str(exc), severity="error")
            return
        self.app.call_from_thread(self.notify, done.format(result=result))
        self.app.call_from_thread(self.refresh_local)

    def action_install(self) -> None:
        tab = self.tab
        if tab == "sets":
            key = self.selected("#s-list")
            if key:
                name = key.split(":", 1)[1]
                self.run_job(lambda: install_set(name, self.root),
                             f"set {name}: " + "{result[installed]} installed")
            return
        if tab == "mine":                  # your text, as it is in the editor
            name = self.editing
            if name:
                text = self.query_one("#l-edit", TextArea).text
                save_local_skill(self.root, name, text)
                self.contents[name] = text
                self.run_job(lambda: install(name, self.root, force=True, content=text),
                             "installed {result} into your agents")
            return
        selector = {"market": "#m-list", "installed": "#i-list"}[tab]
        name = self.selected(selector)
        if name:
            force = tab != "market"
            self.run_job(lambda: install(name, self.root, force=force), "installed {result}")

    def action_remove(self) -> None:
        name = self.selected("#i-list") if self.tab == "installed" else None
        if name:
            self.run_job(lambda: remove(name, self.root), "removed {result}")

    def action_delete(self) -> None:
        if self.tab == "sets":
            key = self.selected("#s-list")
            if key and key.startswith("mine:"):
                self.run_job(lambda: delete_set(self.root, key[5:]), "deleted the set")
            elif key:
                self.notify("community sets can't be deleted - only your own",
                            severity="warning")
        elif self.tab == "mine":
            name = self.selected("#l-list")
            if name:
                self.run_job(lambda: delete_local_skill(self.root, name), "deleted " + name)

    def action_new(self) -> None:
        if self.tab == "sets":
            def made(answer: str) -> None:
                name, _, rest = (answer or "").partition(":")
                skills = [s.strip() for s in rest.replace(",", " ").split() if s.strip()]
                if name.strip() and skills:
                    self.run_job(lambda: create_set(self.root, name.strip(), skills),
                                 "created the set")
            have = ", ".join(s["name"] for s in installed(self.root)[:6])
            self.app.push_screen(Prompt("New set - name: skill, skill, …" +
                                        (f"  (installed: {have})" if have else "")), made)
        elif self.tab == "mine":
            def named(name: str) -> None:
                if name:
                    try:
                        saved = save_local_skill(self.root, name, f"# {name}\n\n")
                    except RuledropError as exc:
                        self.notify(str(exc), severity="error")
                        return
                    self.refresh_local(select=saved)
                    self.editing = saved
                    self.query_one("#l-edit", TextArea).text = self.contents.get(saved, "")
                    self.query_one("#l-edit", TextArea).focus()
                    self.notify(f"new skill {saved} - write it, then ctrl+s")
            self.app.push_screen(Prompt("Name for your skill"), named)

    def action_save(self) -> None:
        name = self.editing if self.tab == "mine" else None
        if name:
            text = self.query_one("#l-edit", TextArea).text
            save_local_skill(self.root, name, text)
            self.contents[name] = text
            self.notify(f"saved {name}" + (" - press i to install it again"
                                            if any(s["name"] == name
                                                   for s in installed(self.root)) else ""))

    def action_refresh(self) -> None:
        from . import _INDEX
        _INDEX.clear()
        self.load_market()
        self.refresh_local()

    def action_filter(self) -> None:
        if self.tab == "market":
            self.query_one("#rd-filter", Input).focus()

    def action_close(self) -> None:
        if isinstance(self.app, DashboardApp):
            self.app.exit()
        else:
            self.dismiss()


class DashboardApp(App):
    def __init__(self, root) -> None:
        super().__init__()
        self.root = root

    def on_mount(self) -> None:
        self.push_screen(SkillsScreen(self.root))


def run(root) -> None:
    DashboardApp(root).run()
