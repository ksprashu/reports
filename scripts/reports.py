#!/usr/bin/env python3
"""Add, remove, and rebuild the reports shelf.

The script uses only the Python standard library. A report is copied
byte for byte. A public report goes to reports/<yyyy-mm>/<slug>/index.html.
A private report goes to private/<yyyy-mm>/<slug>/index.html. The
manifest, both directory pages, and the sitemap are rewritten from that.
"""

from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import html
import json
import os
import re
import shutil
import sys
import tempfile
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CSS_SOURCE = Path(__file__).resolve().parent / "shelf.css"
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
TITLE_MAX = 180
SUMMARY_MAX = 400
TYPE_MAX = 48
SLUG_MAX = 80
SLUG_RE = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*")
FIELDS = ("title", "date", "type", "summary", "slug", "path", "visibility")
PUBLISHED = (
    "index.html",
    "404.html",
    "shelf.css",
    "filters.css",
    "shelf.js",
    "favicon.svg",
    "sitemap.xml",
    "robots.txt",
    "_headers",
    "_routes.json",
    ".nojekyll",
)
# Written by write_pages. stage writes these fresh rather than copying them.
GENERATED = frozenset(
    {"index.html", "404.html", "shelf.css", "filters.css", "sitemap.xml"}
)
SITE_ORIGIN = "https://reports.ksprashu.dev"
REPORT_FILE = re.compile(
    r"(reports|private)/\d{4}-\d{2}/[a-z0-9]+(?:-[a-z0-9]+)*/index\.html"
)


class ReportsError(Exception):
    """A problem with the shelf that the caller can fix."""


def esc(value: str) -> str:
    return html.escape(value, quote=True)


def normalize_space(value: str) -> str:
    return " ".join(value.split())


def slugify(value: str) -> str:
    text = value.casefold()
    text = text.replace("&", " and ")
    text = re.sub(r"[^a-z0-9]+", "-", text)
    return text.strip("-")


def parse_date(value: str) -> str:
    value = value.strip()
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise ReportsError("the date must be written YYYY-MM-DD")
    try:
        dt.date.fromisoformat(value)
    except ValueError as exc:
        raise ReportsError("the date is not a real calendar day") from exc
    return value


def format_date(value: str) -> str:
    year, month, day = value.split("-")
    return f"{int(day)} {MONTHS[int(month) - 1]} {year}"


def check_slug(slug: str) -> str:
    slug = slug.strip()
    if not SLUG_RE.fullmatch(slug) or len(slug) > SLUG_MAX:
        raise ReportsError(
            "a slug is lowercase words and numbers, joined by hyphens, "
            f"at most {SLUG_MAX} characters"
        )
    return slug


def check_text(label: str, value: str, limit: int) -> str:
    text = normalize_space(value)
    if not text:
        raise ReportsError(f"pass a {label}")
    if len(text) > limit:
        raise ReportsError(f"the {label} is longer than {limit} characters")
    return text


def normalize_visibility(value: str | None) -> str:
    if value is None or not str(value).strip():
        return "private"
    text = str(value).strip().lower()
    if text not in {"public", "private"}:
        raise ReportsError("visibility must be public or private")
    return text


def report_path(date: str, slug: str, visibility: str) -> str:
    folder = "reports" if visibility == "public" else "private"
    return f"{folder}/{date[:7]}/{slug}/index.html"


def looks_like_html(raw: bytes) -> bool:
    sample = raw.lstrip(b"\xef\xbb\xbf \t\r\n")[:4096].lower()
    return b"<html" in sample or b"<!doctype html" in sample


def load_manifest(root: Path) -> list[dict[str, str]]:
    path = root / "reports.json"
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ReportsError(f"reports.json is not valid JSON ({exc})") from exc
    if not isinstance(data, dict) or not isinstance(data.get("reports"), list):
        raise ReportsError('reports.json must be an object with a "reports" list')
    reports = []
    for item in data["reports"]:
        if not isinstance(item, dict):
            raise ReportsError("each report in reports.json must be an object")
        reports.append(
            {key: "" if item.get(key) is None else str(item.get(key)) for key in FIELDS}
        )
    return reports


def save_manifest(root: Path, reports: list[dict[str, str]]) -> None:
    ordered = sorted(
        reports,
        key=lambda item: (-int(item["date"].replace("-", "")), item["title"].casefold(), item["slug"]),
    )
    payload = {"reports": [{key: item[key] for key in FIELDS} for item in ordered]}
    text = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    write_atomically(root / "reports.json", text.encode("utf-8"))


def write_atomically(target: Path, data: bytes) -> None:
    # Write a fresh, uniquely named temporary file beside the target and swap
    # it in, so a stop partway through never leaves the target empty or half
    # written, and an old or planted temporary file is never reused.
    fd, temp_name = tempfile.mkstemp(dir=target.parent, prefix=f".{target.name}.", suffix=".tmp")
    temp = Path(temp_name)
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, target)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise


@contextlib.contextmanager
def shelf_lock(root: Path):
    # Commands that read reports.json and write it back hold this lock, so
    # two runs on the same checkout cannot save stale copies over each other.
    # A second run fails at once rather than waiting.
    try:
        import fcntl
    except ImportError:  # no flock on this platform; run one command at a time
        yield
        return
    flags = os.O_CREAT | os.O_RDWR | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(root / ".reports.lock", flags, 0o644)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ReportsError(
                "another reports.py command is running on this checkout; "
                "let it finish, then run this one again"
            ) from None
        yield
    finally:
        os.close(fd)


def refuse_links(root: Path, rel: str) -> None:
    # A link anywhere on the way to a report file could point at another
    # report, including a private one, so a path through any link is refused.
    current = root
    for part in Path(rel).parts:
        current = current / part
        if current.is_symlink():
            raise ReportsError(f"{rel} passes through a link; links are refused")


def kind_for(types: list[str]) -> dict[str, str]:
    # "all" belongs to the fixed All control, so no type may take it.
    used: set[str] = {"all"}
    mapping: dict[str, str] = {}
    for name in sorted(set(types), key=lambda name: (name.casefold(), name)):
        base = slugify(name) or "type"
        kind = base
        number = 2
        while kind in used:
            kind = f"{base}-{number}"
            number += 1
        used.add(kind)
        mapping[name] = kind
    return mapping


def filter_css(kinds: list[tuple[str, str]]) -> str:
    """kinds is (id suffix, data-kind) pairs, including ('all', '')."""
    rules = ["", "/* Type filters. Generated. */"]
    for suffix, kind in kinds:
        ident = f"kind-{suffix}"
        rules.append(
            f".shelf:has(#{ident}:checked) .bar label[for=\"{ident}\"] {{\n"
            "  color: var(--ink);\n"
            "  border-bottom-color: var(--accent);\n"
            "}"
        )
        rules.append(
            f"#{ident}:focus-visible + label {{\n"
            "  outline: 2px solid var(--focus);\n"
            "  outline-offset: 4px;\n"
            "}"
        )
        if not kind:
            continue
        rules.append(
            f".shelf:has(#{ident}:checked) .entry:not([data-kind=\"{kind}\"]) {{\n"
            "  display: none;\n"
            "}"
        )
        rules.append(
            f".shelf:has(#{ident}:checked) .year:not(:has(.entry[data-kind=\"{kind}\"])) {{\n"
            "  display: none;\n"
            "}"
        )
        rules.append(
            f".shelf:has(#{ident}:checked):not(:has(.entry[data-kind=\"{kind}\"])) .none {{\n"
            "  display: block;\n"
            "}"
        )
    return "\n".join(rules) + "\n"


def report_href(item: dict[str, str], here: str) -> str:
    parent = Path(item["path"]).parent.as_posix()
    if here == "private":
        if parent.startswith("private/"):
            return parent[len("private/") :] + "/"
        return "../" + parent + "/"
    return parent + "/"


def render_catalog(reports: list[dict[str, str]], here: str) -> str:
    if not reports:
        if here == "private":
            copy = "Public and private reports are listed on this page."
        else:
            copy = "Public reports appear here."
        return f"""<div class="empty">
  <p class="empty-title">Nothing on the shelf.</p>
  <p class="empty-copy">{copy}</p>
</div>"""

    kinds = kind_for([item["type"] for item in reports])
    counts: dict[str, int] = {}
    for item in reports:
        counts[item["type"]] = counts.get(item["type"], 0) + 1
    type_names = sorted(counts, key=lambda name: (name.casefold(), name))

    controls = [
        '<input class="kind" type="radio" name="kind" id="kind-all" checked>',
        f'<label for="kind-all">All<span class="n">{len(reports)}</span></label>',
    ]
    for name in type_names:
        kind = kinds[name]
        controls.append(
            f'<input class="kind" type="radio" name="kind" id="kind-{esc(kind)}">'
        )
        controls.append(
            f'<label for="kind-{esc(kind)}">{esc(name)}<span class="n">{counts[name]}</span></label>'
        )

    years: list[tuple[str, list[dict[str, str]]]] = []
    for item in reports:
        year = item["date"][:4]
        if not years or years[-1][0] != year:
            years.append((year, []))
        years[-1][1].append(item)

    sections = []
    for year, items in years:
        rows = []
        for item in items:
            href = report_href(item, here)
            kind = kinds[item["type"]]
            visibility = ""
            if here == "private":
                visibility = f'\n            <p class="vis">{esc(item["visibility"])}</p>'
            rows.append(
                "        <tr class=\"entry\" data-kind=\"{kind}\">\n"
                "          <td class=\"when\"><time datetime=\"{date}\">{shown}</time></td>\n"
                "          <td>\n"
                "            <a class=\"title\" href=\"{href}\">{title}</a>{visibility}\n"
                "            <p class=\"summary\">{summary}</p>\n"
                "          </td>\n"
                "          <td class=\"kind\">{type_name}</td>\n"
                "        </tr>".format(
                    kind=esc(kind),
                    date=esc(item["date"]),
                    shown=esc(format_date(item["date"])),
                    href=esc(href),
                    title=esc(item["title"]),
                    visibility=visibility,
                    summary=esc(item["summary"]),
                    type_name=esc(item["type"]),
                )
            )
        sections.append(
            f"""<section class="year">
  <h2>{esc(year)}</h2>
  <div class="table-wrap">
    <table>
      <caption class="visually-hidden">Reports from {esc(year)}, newest first</caption>
      <thead>
        <tr>
          <th class="when" scope="col">Date</th>
          <th scope="col">Report</th>
          <th class="kind" scope="col">Type</th>
        </tr>
      </thead>
      <tbody>
{chr(10).join(rows)}
      </tbody>
    </table>
  </div>
</section>"""
        )

    body = """<div class="shelf">
  <div class="bar" role="radiogroup" aria-label="Filter by type">
    {controls}
  </div>
  <div class="catalog">
    <p class="none">Nothing of this type.</p>
    {sections}
  </div>
</div>""".format(
        controls="\n    ".join(controls),
        sections="\n    ".join(sections),
    )
    return body


def page(
    body: str,
    title: str,
    description: str,
    lede: str,
    asset_prefix: str = "",
    filters_href: str | None = None,
    robots: str | None = None,
) -> str:
    robots_tag = f'<meta name="robots" content="{esc(robots)}">\n' if robots else ""
    filters = filters_href if filters_href is not None else f"{asset_prefix}filters.css"
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="description" content="{esc(description)}">
{robots_tag}<meta name="referrer" content="strict-origin-when-cross-origin">
<meta name="color-scheme" content="light dark">
<meta name="theme-color" content="#ebe4d6" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#131210" media="(prefers-color-scheme: dark)">
<meta http-equiv="Content-Security-Policy" content="default-src 'self'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self'; base-uri 'none'; form-action 'none'; connect-src 'none'; object-src 'none'; frame-ancestors 'none'">
<title>{esc(title)}</title>
<link rel="icon" href="{asset_prefix}favicon.svg" type="image/svg+xml">
<link rel="preload" href="{asset_prefix}fonts/fraunces-latin.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="{asset_prefix}shelf.css">
<link rel="stylesheet" href="{filters}">
<script src="{asset_prefix}shelf.js"></script>
</head>
<body>
<a class="skip" href="#main">Skip to reports</a>
<header class="wrap">
  <div class="mast">
    <p class="who"><span class="tick" aria-hidden="true"></span>Prashanth K S</p>
    <button class="theme" id="theme" type="button" aria-pressed="false">Dark</button>
  </div>
  <h1>Reports</h1>
  <p class="lede">{esc(lede)}</p>
</header>
<main class="wrap" id="main">
{body}
</main>
<footer class="wrap colophon">
  <div class="lines">
    <p>Prashanth K S</p>
    <p><a href="https://github.com/ksprashu/reports">Source</a><span aria-hidden="true"> · </span>No trackers</p>
  </div>
  <p class="credit">Set in Fraunces and IBM Plex Mono.</p>
</footer>
</body>
</html>
"""


def generated(text: str) -> str:
    return "<!-- Generated by scripts/reports.py. Do not edit by hand. -->\n" + text


def write_sitemap(root: Path, public: list[dict[str, str]]) -> None:
    lines = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
        f"  <url><loc>{SITE_ORIGIN}/</loc></url>",
    ]
    for item in public:
        parent = Path(item["path"]).parent.as_posix()
        lines.append(f"  <url><loc>{esc(f'{SITE_ORIGIN}/{parent}/')}</loc></url>")
    lines.append("</urlset>")
    (root / "sitemap.xml").write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def write_pages(root: Path, reports: list[dict[str, str]]) -> None:
    if not CSS_SOURCE.is_file():
        raise ReportsError(f"missing {CSS_SOURCE}")
    ordered = sorted(
        reports,
        key=lambda item: (-int(item["date"].replace("-", "")), item["title"].casefold(), item["slug"]),
    )
    public = [item for item in ordered if item["visibility"] == "public"]
    public_body = render_catalog(public, "root")
    private_body = render_catalog(ordered, "private")
    index = generated(
        page(
            public_body,
            "Reports · Prashanth K S",
            "Public reports by Prashanth K S.",
            "A public shelf of notes, briefings, and longer reports.",
        )
    )
    private_index = generated(
        page(
            private_body,
            "All reports · Prashanth K S",
            "Every report on the shelf.",
            "Every report, public and private.",
            asset_prefix="../",
            filters_href="filters.css",
            robots="noindex",
        )
    )
    missing = generated(
        page(
            """<div class="empty">
  <p class="empty-title">This page is not on the shelf.</p>
  <p class="empty-copy"><a class="back" href="/">Back to the reports</a></p>
</div>""",
            "Not on the shelf · Prashanth K S",
            "That page is not on the public reports shelf.",
            "A public shelf of notes, briefings, and longer reports.",
            # The 404 page is served at whatever path was missing, so its
            # links start at the site root. Every other page stays relative.
            asset_prefix="/",
        )
    )
    css = (
        "/* Generated by scripts/reports.py. Do not edit by hand. */\n\n"
        + CSS_SOURCE.read_text(encoding="utf-8")
    )
    (root / "index.html").write_text(index, encoding="utf-8", newline="\n")
    (root / "404.html").write_text(missing, encoding="utf-8", newline="\n")
    (root / "shelf.css").write_text(css, encoding="utf-8", newline="\n")
    (root / "filters.css").write_text(types_css(public), encoding="utf-8", newline="\n")
    private_dir = root / "private"
    private_dir.mkdir(parents=True, exist_ok=True)
    (private_dir / "index.html").write_text(private_index, encoding="utf-8", newline="\n")
    (private_dir / "filters.css").write_text(types_css(ordered), encoding="utf-8", newline="\n")
    write_sitemap(root, public)


def types_css(reports: list[dict[str, str]]) -> str:
    if not reports:
        return "/* No type filters while this list is empty. */\n"
    kinds = kind_for([item["type"] for item in reports])
    css_kinds = [("all", "")]
    for name in sorted({item["type"] for item in reports}, key=lambda name: (name.casefold(), name)):
        kind = kinds[name]
        css_kinds.append((kind, kind))
    return filter_css(css_kinds)


def found_reports(root: Path) -> set[str]:
    found: set[str] = set()
    for folder in ("reports", "private"):
        base = root / folder
        if not base.is_dir():
            continue
        for path in base.rglob("index.html"):
            rel = path.relative_to(root).as_posix()
            if rel == "private/index.html":
                continue
            found.add(rel)
    return found


def check_reports(
    root: Path,
    reports: list[dict[str, str]],
    ignore_paths: set[str] | None = None,
) -> list[dict[str, str]]:
    seen: set[str] = set()
    cleaned = []
    for item in reports:
        for key in FIELDS:
            if key == "visibility":
                continue
            if not str(item.get(key, "")).strip():
                raise ReportsError(f"a report is missing {key}")
        slug = check_slug(item["slug"])
        date = parse_date(item["date"])
        title = check_text("title", item["title"], TITLE_MAX)
        summary = check_text("summary", item["summary"], SUMMARY_MAX)
        type_name = check_text("type", item["type"], TYPE_MAX)
        visibility = normalize_visibility(item.get("visibility", ""))
        if not str(item.get("visibility", "")).strip() and item["path"].startswith("reports/"):
            raise ReportsError(
                f"{slug} is filed as public but has no visibility; set it to public or private"
            )
        path = report_path(date, slug, visibility)
        if item["path"] != path:
            raise ReportsError(f"{slug} is filed at {item['path']}, expected {path}")
        if slug in seen:
            raise ReportsError(f"slug {slug} is listed twice")
        seen.add(slug)
        file_path = root / path
        if not file_path.is_file():
            raise ReportsError(f"missing {path}")
        cleaned.append(
            {
                "title": title,
                "date": date,
                "type": type_name,
                "summary": summary,
                "slug": slug,
                "path": path,
                "visibility": visibility,
            }
        )
        if not REPORT_FILE.fullmatch(path):
            raise ReportsError(f"{slug} has an unexpected path {path}")
    on_disk = found_reports(root) - (ignore_paths or set())
    listed = {item["path"] for item in cleaned}
    extra = sorted(on_disk - listed)
    if extra:
        raise ReportsError("report file with no manifest row: " + ", ".join(extra))
    return cleaned


def rebuild(root: Path) -> int:
    reports = check_reports(root, load_manifest(root))
    save_manifest(root, reports)
    write_pages(root, reports)
    return len(reports)


def inside(root: Path, path: Path) -> Path:
    root_r = root.resolve()
    path_r = path.resolve()
    if path_r != root_r and root_r not in path_r.parents:
        raise ReportsError(f"refusing to touch {path}")
    return path_r


def remove_empty_parents(start: Path, stop: Path) -> None:
    current = start
    stop_r = stop.resolve()
    while current.resolve() != stop_r:
        parent = current.parent
        if current.exists() and any(current.iterdir()):
            return
        if current.exists():
            current.rmdir()
        if parent == current:
            return
        current = parent


def delete_report_file(root: Path, rel: str) -> None:
    if not REPORT_FILE.fullmatch(rel):
        raise ReportsError(f"refusing to delete {rel}")
    # A linked slug folder could lead to another report's folder, and the
    # whole folder is deleted below, so a path through any link is refused.
    refuse_links(root, rel)
    path = inside(root, root / rel)
    top = (root / rel.split("/", 1)[0]).resolve()
    if top not in path.parents:
        raise ReportsError(f"refusing to delete {rel}")
    slug_dir = path.parent
    if slug_dir.is_dir():
        shutil.rmtree(slug_dir)
    elif path.is_file():
        path.unlink()
    remove_empty_parents(slug_dir.parent, root)


def add_report(
    root: Path,
    html_path: Path,
    title: str,
    date: str,
    type_name: str,
    summary: str,
    slug: str | None,
    visibility: str = "private",
) -> tuple[str, str]:
    title = check_text("title", title, TITLE_MAX)
    summary = check_text("summary", summary, SUMMARY_MAX)
    type_name = check_text("type", type_name, TYPE_MAX)
    date = parse_date(date)
    visibility = normalize_visibility(visibility)
    if slug is None:
        slug = slugify(title)[:SLUG_MAX].strip("-")
        if not slug:
            raise ReportsError("could not make a slug from the title; pass --slug")
    slug = check_slug(slug)

    source = html_path.expanduser()
    if not source.is_file():
        raise ReportsError(f"no HTML file at {html_path}")
    raw = source.read_bytes()
    if not raw.strip():
        raise ReportsError("the HTML file is empty")
    if not looks_like_html(raw):
        raise ReportsError("the file must be a standalone HTML document")

    reports = load_manifest(root)
    previous = next((item for item in reports if item["slug"] == slug), None)
    if previous and not REPORT_FILE.fullmatch(previous["path"]):
        raise ReportsError(f"{slug} has an unexpected path {previous['path']}")
    rel = report_path(date, slug, visibility)
    # The new path is ignored too, so an add that stopped after writing the
    # new copy, before it deleted the old one or saved the manifest, can be
    # finished by running the same add again.
    ignore = {rel} | ({previous["path"]} if previous else set())
    others = check_reports(root, [item for item in reports if item["slug"] != slug], ignore)

    refuse_links(root, rel)
    dest = root / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    # The source may be the file being replaced, for example when a move is
    # retried from its new copy, so the new copy is swapped in whole.
    write_atomically(dest, raw)
    if previous and previous["path"] != rel:
        delete_report_file(root, previous["path"])

    entry = {
        "title": title,
        "date": date,
        "type": type_name,
        "summary": summary,
        "slug": slug,
        "path": rel,
        "visibility": visibility,
    }
    others.append(entry)
    save_manifest(root, others)
    write_pages(root, others)
    return ("updated" if previous else "added"), rel


def remove_report(root: Path, slug: str) -> None:
    slug = check_slug(slug)
    reports = load_manifest(root)
    match = next((item for item in reports if item["slug"] == slug), None)
    if match is None:
        raise ReportsError(f"no report with slug {slug}")
    others = check_reports(
        root, [item for item in reports if item["slug"] != slug], {match["path"]}
    )
    delete_report_file(root, match["path"])
    # Pages first, manifest last: until the manifest is saved the slug is
    # still listed, so a repeated remove can finish the takedown.
    write_pages(root, others)
    save_manifest(root, others)


def stage(root: Path, dest: Path) -> None:
    dest = dest.resolve()
    if dest == dest.anchor or dest.name != "_site":
        raise ReportsError("the stage destination must be a folder named _site")
    if dest.exists():
        shutil.rmtree(dest)
    dest.mkdir(parents=True)
    def copy(rel: str) -> None:
        # Copy one regular file, never through a link.
        refuse_links(root, rel)
        source = root / rel
        if not source.is_file():
            raise ReportsError(f"missing {rel}; run rebuild first")
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)

    # The catalog pages are written fresh from the manifest instead of
    # copied, so a stage after an interrupted add or remove never publishes
    # a stale index or sitemap that still lists a report as public.
    listed = check_reports(root, load_manifest(root))
    for name in PUBLISHED:
        if name not in GENERATED:
            copy(name)
    fonts = root / "fonts"
    if not fonts.is_dir() or fonts.is_symlink():
        raise ReportsError("missing fonts/")
    for path in sorted(fonts.iterdir()):
        if path.suffix in {".woff2", ".txt"}:
            copy(f"fonts/{path.name}")
    # Only reports listed in the manifest are published, so a stray file
    # under reports/ or private/ never reaches the site.
    for item in listed:
        copy(item["path"])
    write_pages(dest, listed)


def make_server(root: Path, port: int) -> ThreadingHTTPServer:
    class Handler(SimpleHTTPRequestHandler):
        extensions_map = {
            **SimpleHTTPRequestHandler.extensions_map,
            ".woff2": "font/woff2",
            ".svg": "image/svg+xml",
            ".json": "application/json",
        }

        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(root), **kwargs)

        def send_error(self, code, message=None, explain=None):
            page_path = root / "404.html"
            if code == 404 and page_path.is_file():
                body = page_path.read_bytes()
                self.send_response(404)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                if self.command != "HEAD":
                    self.wfile.write(body)
                return
            super().send_error(code, message, explain)

    return ThreadingHTTPServer(("127.0.0.1", port), Handler)


def serve(root: Path, port: int) -> None:
    # Serve a staged copy, never the checkout, so a report open in the
    # preview cannot read Git metadata or any other file that is not part
    # of the site.
    with tempfile.TemporaryDirectory() as work:
        site = Path(work) / "_site"
        with shelf_lock(root):
            stage(root, site)
        serve_folder(site, port)


def serve_folder(site: Path, port: int) -> None:
    server = make_server(site, port)
    bound = server.server_address[1]
    print(f"Open http://127.0.0.1:{bound}/")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="reports.py",
        description="Add, remove, and rebuild the reports shelf.",
        epilog=(
            "examples:\n"
            "  python3 scripts/reports.py add ./note.html --title \"A note\" "
            "--date 2026-11-28 --type Note --summary \"One sentence.\" "
            "--visibility public\n"
            "  python3 scripts/reports.py remove a-note\n"
            "  python3 scripts/reports.py rebuild\n"
            "  python3 scripts/reports.py serve"
        ),
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    commands = parser.add_subparsers(dest="cmd", required=True)

    add = commands.add_parser("add", help="copy one HTML report onto the shelf")
    add.add_argument("html", help="path to the finished HTML file")
    add.add_argument("--title", required=True)
    add.add_argument("--date", required=True, help="YYYY-MM-DD")
    add.add_argument("--type", required=True, dest="type_name")
    add.add_argument("--summary", required=True)
    add.add_argument("--slug", help="lowercase words joined by hyphens")
    add.add_argument(
        "--visibility",
        choices=("public", "private"),
        default="private",
        help="public or private; omitted means private",
    )

    remove = commands.add_parser("remove", help="take one report off the shelf")
    remove.add_argument("slug")

    commands.add_parser("rebuild", help="rewrite the directory from reports.json")

    stage_cmd = commands.add_parser("stage", help="copy the publishable site into _site")
    stage_cmd.add_argument("dest")

    serve_cmd = commands.add_parser("serve", help="preview the shelf at /")
    serve_cmd.add_argument("--port", type=int, default=8000)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.cmd in {"add", "remove", "rebuild", "stage"}:
            with shelf_lock(ROOT):
                run(args)
        elif args.cmd == "serve":
            serve(ROOT, args.port)
        else:
            parser.error(f"unknown command {args.cmd}")
    except ReportsError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


def run(args: argparse.Namespace) -> None:
    if args.cmd == "add":
        action, rel = add_report(
            ROOT,
            Path(args.html),
            args.title,
            args.date,
            args.type_name,
            args.summary,
            args.slug,
            args.visibility,
        )
        print(f"{action} {rel}")
    elif args.cmd == "remove":
        remove_report(ROOT, args.slug)
        print(f"removed {args.slug}")
    elif args.cmd == "rebuild":
        count = rebuild(ROOT)
        print(f"rebuilt {count} reports")
    elif args.cmd == "stage":
        stage(ROOT, Path(args.dest))
        print(f"staged {args.dest}")


if __name__ == "__main__":
    sys.exit(main())
