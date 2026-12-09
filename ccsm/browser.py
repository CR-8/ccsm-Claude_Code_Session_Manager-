"""A small text browser inside the harness.

Pages are fetched with the standard library and turned from HTML into Markdown by a
little parser (headings, paragraphs, lists, links, code, quotes, tables as rows); scripts,
styles and the like are dropped. Anything that is not a URL is searched on DuckDuckGo's
lite page. Links are listed and numbered beside the page; back and forward keep a
history; `s` hands the page to the current thread as context, marked as untrusted, since
a web page can say anything.
"""

from __future__ import annotations

import re
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser

from rich.text import Text
from textual import on, work
from textual.binding import Binding
from textual.containers import Horizontal, VerticalScroll
from textual.screen import Screen
from textual.widgets import Input, Markdown, OptionList, Static
from textual.widgets.option_list import Option

from . import __version__

MAX_BYTES = 3_000_000
MAX_CHARS = 80_000
SEARCH = "https://lite.duckduckgo.com/lite/?q="
UA = f"Mozilla/5.0 (compatible; ccsm-browser/{__version__})"
SKIP = {"script", "style", "noscript", "svg", "template", "iframe", "canvas", "button",
        "select", "option", "nav", "aside", "footer", "menu"}
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source",
        "track", "wbr"}
# site chrome, by class, id or role: menus, sidebars, footers, cookie bars, edit links...
CHROME_WORDS = {"nav", "navbar", "navbox", "navigation", "menu", "dropdown", "toolbar",
                "sidebar", "footer", "breadcrumb", "breadcrumbs", "cookie", "consent", "banner",
                "toc", "portlet", "catlinks", "noprint", "editsection", "share", "social",
                "advert", "ads", "promo", "subscribe", "newsletter", "contentinfo",
                "complementary"}
NEVER_SKIP = {"html", "body", "main", "article"}


def chrome(attrs: dict) -> bool:
    """A class, id or role with a chrome word as one of its - or _ separated parts."""
    tokens = " ".join(str(attrs.get(k) or "") for k in ("class", "id", "role")).lower().split()
    return any(part in CHROME_WORDS for t in tokens for part in re.split(r"[-_]", t))
BLOCK = {"p", "div", "section", "article", "main", "header", "figure", "figcaption",
         "table", "tr", "ul", "ol", "dl", "dt", "dd", "form", "details", "summary"}


class BrowserError(Exception):
    pass


def resolve(text: str) -> str:
    """A URL as typed, with https:// added, or a search for anything else."""
    text = text.strip()
    if re.match(r"^https?://", text, re.I):
        return text
    if " " not in text and re.match(r"^[\w-]+(\.[\w-]+)+(:\d+)?(/.*)?$", text):
        return "https://" + text
    return SEARCH + urllib.parse.quote_plus(text)


def fetch(url: str, timeout: float = 20) -> tuple[str, str, str]:
    """(final url, content type, text) - http(s) only, at most a few MB."""
    if urllib.parse.urlparse(url).scheme not in ("http", "https"):
        raise BrowserError("only http and https pages")
    request = urllib.request.Request(url, headers={"User-Agent": UA,
                                                   "Accept": "text/html,text/plain;q=0.9"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            raw = response.read(MAX_BYTES + 1)
            kind = response.headers.get_content_type()
            charset = response.headers.get_content_charset()
            final = response.geturl()
    except urllib.error.HTTPError as exc:
        raise BrowserError(f"HTTP {exc.code} {exc.reason}") from None
    except (urllib.error.URLError, OSError, ValueError) as exc:
        raise BrowserError(str(getattr(exc, "reason", exc))) from None
    if not charset:
        m = re.search(rb'<meta[^>]+charset=["\']?([\w-]+)', raw[:4096], re.I)
        charset = m.group(1).decode() if m else "utf-8"
    try:
        text = raw[:MAX_BYTES].decode(charset, "replace")
    except LookupError:
        text = raw[:MAX_BYTES].decode("utf-8", "replace")
    return final, kind, text


class _ToMarkdown(HTMLParser):
    def __init__(self, base: str, strip_chrome: bool = True) -> None:
        super().__init__(convert_charrefs=True)
        self.strip_chrome = strip_chrome
        self.base, self.out, self.links = base, [], []
        self.skip, self.skip_tag = 0, ""     # inside a skipped element, and its tag
        self.pre = 0
        self.lists: list = []
        self.link: list | None = None
        self.title, self.in_title = "", False
        self.only_main = False          # set when the page has <main> or <article>
        self.main = 0

    def _emit(self, text: str) -> None:
        if self.only_main and not self.main:
            return
        if self.link is not None:
            self.link[1] += text
        else:
            self.out.append(text)

    def _break(self, n: int = 2) -> None:
        if self.link is None and (self.main or not self.only_main):
            self.out.append("\n" * n)

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "title":
            self.in_title = True
        if self.skip:                   # count nested tags of the same name to find its end
            if tag == self.skip_tag:
                self.skip += 1
            return
        if tag not in VOID and tag not in NEVER_SKIP and \
                (tag in SKIP or (self.strip_chrome and chrome(a))):
            self.skip, self.skip_tag = 1, tag
            return
        if tag in ("main", "article"):
            self.main += 1
        if tag in BLOCK:
            self._break()
        if re.fullmatch(r"h[1-6]", tag):
            self._break()
            self._emit("#" * int(tag[1]) + " ")
        elif tag == "br":
            self._emit("  \n")
        elif tag == "hr":
            self._break()
            self._emit("---")
            self._break()
        elif tag in ("ul", "ol"):
            self.lists.append([tag, 0])
        elif tag == "li":
            self._break(1)
            depth = max(0, len(self.lists) - 1)
            kind = self.lists[-1] if self.lists else ["ul", 0]
            kind[1] += 1
            self._emit("  " * depth + (f"{kind[1]}. " if kind[0] == "ol" else "- "))
        elif tag == "pre":
            self._break()
            self._emit("```\n")
            self.pre += 1
        elif tag == "code" and not self.pre:
            self._emit("`")
        elif tag in ("strong", "b"):
            self._emit("**")
        elif tag in ("em", "i"):
            self._emit("*")
        elif tag == "blockquote":
            self._break()
            self._emit("> ")
        elif tag in ("td", "th"):
            self._emit(" | ")
        elif tag == "img" and a.get("alt"):
            self._emit(f"[image: {a['alt'].strip()}]")
        elif tag == "a" and a.get("href") and self.link is None:
            href = urllib.parse.urljoin(self.base, a["href"])
            if urllib.parse.urlparse(href).scheme in ("http", "https"):
                self.link = [href, ""]

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False
        if self.skip:
            if tag == self.skip_tag:
                self.skip -= 1
            return
        if tag in ("main", "article"):
            self.main = max(0, self.main - 1)
        if tag == "a" and self.link is not None:
            href, text = self.link
            self.link = None
            text = " ".join(text.split()).replace("[", "(").replace("]", ")")
            if text and (self.main or not self.only_main):
                self.links.append((text, href))
                self.out.append(f"[{text}]({href}) ")
        elif tag == "pre":
            self.pre = max(0, self.pre - 1)
            self._emit("\n```")
            self._break()
        elif tag == "code" and not self.pre:
            self._emit("`")
        elif tag in ("strong", "b"):
            self._emit("**")
        elif tag in ("em", "i"):
            self._emit("*")
        elif tag in ("ul", "ol") and self.lists:
            self.lists.pop()
            self._break()
        elif tag in BLOCK or re.fullmatch(r"h[1-6]", tag) or tag == "blockquote":
            self._break()

    def handle_data(self, data):
        if self.in_title:
            self.title += data
        if self.skip:
            return
        if self.pre:
            self._emit(data)
        else:
            text = re.sub(r"\s+", " ", data)
            if text.strip() or (self.out and not self.out[-1].endswith((" ", "\n"))):
                self._emit(text)


def to_markdown(html: str, base: str, strip_chrome: bool = True) -> tuple[str, str, list]:
    """(title, markdown, [(link text, url)]) for a page. If leaving out the site's chrome
    leaves next to nothing, the page is read again with it."""
    if strip_chrome:
        title, text, links = _convert(html, base, True)
        if len(text) >= 300 or len(html) < 3000:
            return title, text, links
    return _convert(html, base, False)


def _convert(html: str, base: str, strip_chrome: bool) -> tuple[str, str, list]:
    parser = _ToMarkdown(base, strip_chrome)
    parser.only_main = bool(re.search(r"<(main|article)[\s>]", html, re.I))
    try:
        parser.feed(html)
        parser.close()
    except (AssertionError, ValueError):
        pass                    # broken markup: keep what was read
    text = "".join(parser.out)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return " ".join(parser.title.split()), text, parser.links


def search_results(html: str) -> tuple[str, list]:
    """DuckDuckGo lite's results as Markdown, and their links. Ads are left out."""
    def clean(s: str) -> str:
        return " ".join(re.sub(r"<[^>]+>", "", _unescape(s)).split())
    links = re.findall(r"<a[^>]+href=\"([^\"]+)\"[^>]*class='result-link'[^>]*>(.*?)</a>",
                       html, re.S)
    snippets = re.findall(r"class='result-snippet'[^>]*>(.*?)</td>", html, re.S)
    found = []
    for i, (href, title) in enumerate(links):
        href = _unescape(href)
        target = urllib.parse.parse_qs(urllib.parse.urlparse(href).query).get("uddg", [href])[0]
        if target.startswith("//"):
            target = "https:" + target
        if not target.startswith("http") or "duckduckgo.com/y.js" in target:
            continue
        found.append((clean(title), target, clean(snippets[i]) if i < len(snippets) else ""))
    lines = [f"{i}. [{t}]({u})  \n   {s}" for i, (t, u, s) in enumerate(found, 1)]
    return "\n".join(lines) or "No results.", [(t, u) for t, u, _ in found]


def _unescape(text: str) -> str:
    import html
    return html.unescape(text)


def load(url: str) -> dict:
    """Fetch and convert: {url, title, markdown, links}."""
    final, kind, body = fetch(url)
    if final.startswith(SEARCH.split("?")[0]):
        query = urllib.parse.parse_qs(urllib.parse.urlparse(final).query).get("q", [""])[0]
        markdown, links = search_results(body)
        return {"url": final, "title": f"search: {query}", "markdown": markdown, "links": links}
    if kind in ("text/plain", "text/markdown"):
        return {"url": final, "title": final, "markdown": body[:MAX_CHARS], "links": []}
    if "html" not in kind and "xml" not in kind:
        raise BrowserError(f"{kind} is not a page this browser can show")
    title, markdown, links = to_markdown(body, final)
    if len(markdown) > MAX_CHARS:
        markdown = markdown[:MAX_CHARS] + "\n\n*…the rest of the page is cut off.*"
    return {"url": final, "title": title or final, "markdown": markdown, "links": links}


class BrowserScreen(Screen):
    """The browser. `send` is called with a page to hand it to the current thread."""

    CSS = """
    BrowserScreen { background: $background; }
    #b-url { margin: 1 2 0 2; }
    #b-status { height: 1; padding: 0 3; color: $text-muted; }
    #b-body { height: 1fr; }
    #b-page { width: 1fr; padding: 0 3; }
    #b-links { width: 42; border-left: solid $panel-lighten-1; }
    #b-hint { height: 1; padding: 0 3; color: $text-muted; }
    """
    BINDINGS = [Binding("escape", "close", "close"), Binding("ctrl+l", "address", "address"),
                Binding("alt+left", "back", "back"), Binding("alt+right", "forward", "forward"),
                Binding("ctrl+k", "links", "links"), Binding("s", "send", "send"),
                Binding("r", "reload", "reload"), Binding("b", "back", "back", show=False),
                Binding("f", "forward", "forward", show=False)]

    def __init__(self, start: str = "", send=None) -> None:
        super().__init__()
        self.start, self.send = start, send
        self.history: list = []
        self.at = -1
        self.page: dict | None = None
        self.urls: list = []

    def compose(self):
        yield Input(placeholder="search or enter an address", id="b-url")
        yield Static(id="b-status")
        with Horizontal(id="b-body"):
            with VerticalScroll(id="b-page"):
                yield Markdown(id="b-md", open_links=False)
            yield OptionList(id="b-links")
        yield Static(Text("enter go · ctrl+l address · b / f back, forward · ctrl+k links · "
                          "s send to thread · r reload · esc close"), id="b-hint")

    def on_mount(self) -> None:
        if self.start:
            self.go(self.start)
        else:
            self.query_one("#b-md", Markdown).update(
                "# Browser\n\nType a search or an address above. Links open here; `s` sends "
                "the page to the thread you came from.")
            self.query_one("#b-url", Input).focus()

    def go(self, text: str, record: bool = True) -> None:
        url = resolve(text)
        self.query_one("#b-url", Input).value = url
        self.query_one("#b-status", Static).update(f"loading {url}…")
        self.fetch_page(url, record)

    @work(thread=True, exclusive=True)
    def fetch_page(self, url: str, record: bool) -> None:
        try:
            page = load(url)
        except BrowserError as exc:
            self.app.call_from_thread(self.failed, url, str(exc))
            return
        self.app.call_from_thread(self.show, page, record)

    def failed(self, url: str, why: str) -> None:
        self.query_one("#b-status", Static).update(Text(f"{url} - {why}", "red"))

    def show(self, page: dict, record: bool) -> None:
        self.page = page
        if record:
            self.history = self.history[:self.at + 1] + [page["url"]]
            self.at = len(self.history) - 1
        self.query_one("#b-url", Input).value = page["url"]
        self.query_one("#b-status", Static).update(
            Text(page["title"][:120], "bold") + Text(f"  ·  {len(page['links'])} links", "dim"))
        self.query_one("#b-md", Markdown).update(page["markdown"])
        self.query_one("#b-page", VerticalScroll).scroll_home(animate=False)
        box = self.query_one("#b-links", OptionList)
        box.clear_options()
        self.urls = [u for _, u in page["links"][:300]]     # a page may repeat a link
        box.add_options([Option(Text(f"{i:>3} ", "dim") + Text(t[:34]), id=f"link-{i}")
                         for i, (t, _) in enumerate(page["links"][:300])])
        self.query_one("#b-page", VerticalScroll).focus()

    @on(Input.Submitted, "#b-url")
    def submitted(self, event: Input.Submitted) -> None:
        if event.value.strip():
            self.go(event.value)

    @on(OptionList.OptionSelected, "#b-links")
    def link_chosen(self, event: OptionList.OptionSelected) -> None:
        self.go(self.urls[event.option_index])

    @on(Markdown.LinkClicked)
    def link_clicked(self, event: Markdown.LinkClicked) -> None:
        href = event.href
        if self.page:
            href = urllib.parse.urljoin(self.page["url"], href)
        self.go(href)

    def action_address(self) -> None:
        self.query_one("#b-url", Input).focus()

    def action_links(self) -> None:
        self.query_one("#b-links", OptionList).focus()

    def action_back(self) -> None:
        if self.at > 0:
            self.at -= 1
            self.go(self.history[self.at], record=False)

    def action_forward(self) -> None:
        if self.at < len(self.history) - 1:
            self.at += 1
            self.go(self.history[self.at], record=False)

    def action_reload(self) -> None:
        if self.page:
            self.go(self.page["url"], record=False)

    def action_send(self) -> None:
        if self.page and self.send:
            self.send(self.page)
            self.dismiss()

    def action_close(self) -> None:
        self.dismiss()
