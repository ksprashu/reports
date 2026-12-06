#!/usr/bin/env python3
"""Checks for the reports shelf. Uses the standard library only."""

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import reports

HTML = b"<!DOCTYPE html><html><head><title>x</title></head><body>kept as is</body></html>\n"


def page(text: bytes = HTML) -> Path:
    folder = Path(tempfile.mkdtemp())
    path = folder / "piece.html"
    path.write_bytes(text)
    return path


class ShelfTests(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, True)

    def add(self, **kwargs):
        defaults = dict(
            html_path=page(),
            title="A note",
            date="2026-11-02",
            type_name="Note",
            summary="One sentence.",
            slug=None,
        )
        defaults.update(kwargs)
        return reports.add_report(self.root, **defaults)

    def test_empty_shelf(self) -> None:
        count = reports.rebuild(self.root)
        self.assertEqual(count, 0)
        index = (self.root / "index.html").read_text(encoding="utf-8")
        self.assertIn("Nothing on the shelf.", index)
        self.assertIn("Prashanth K S", index)
        self.assertIn('href="shelf.css"', index)
        self.assertNotIn('href="/', index)
        self.assertNotIn("<table", index)
        manifest = (self.root / "reports.json").read_text(encoding="utf-8")
        self.assertEqual(manifest, '{\n  "reports": []\n}\n')

    def test_add_copies_bytes_and_orders_newest_first(self) -> None:
        raw = b"<!DOCTYPE html><html><body>caf\xc3\xa9 &amp; bytes \t</body></html>"
        source = page(raw)
        action, rel = reports.add_report(
            self.root,
            source,
            title="Older note",
            date="2026-09-14",
            type_name="Briefing",
            summary="The older one.",
            slug=None,
            visibility="public",
        )
        self.assertEqual(action, "added")
        self.assertEqual(rel, "reports/2026-09/older-note/index.html")
        self.assertEqual((self.root / rel).read_bytes(), raw)

        self.add(
            title="Newer note",
            date="2026-11-28",
            type_name="Note",
            summary="The newer one.",
            visibility="public",
        )
        index = (self.root / "index.html").read_text(encoding="utf-8")
        self.assertLess(index.index("Newer note"), index.index("Older note"))
        self.assertIn('href="reports/2026-11/newer-note/"', index)
        self.assertNotIn('href="/', index)
        self.assertIn("28 Nov 2026", index)
        self.assertIn("14 Sep 2026", index)
        self.assertIn(">Briefing<", index)
        self.assertIn("The older one.", index)
        css = (self.root / "filters.css").read_text(encoding="utf-8")
        self.assertIn('[data-kind="briefing"]', css)
        self.assertIn('[data-kind="note"]', css)

    def test_html_in_the_title_is_escaped(self) -> None:
        self.add(title='A <script>alert(1)</script>', summary="Safe & sound.", visibility="public")
        index = (self.root / "index.html").read_text(encoding="utf-8")
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", index)
        self.assertNotIn("<script>alert(1)</script>", index)
        self.assertIn("Safe &amp; sound.", index)

    def test_replace_moves_the_month(self) -> None:
        self.add(slug="kept", date="2026-11-02", title="First")
        raw = b"<!DOCTYPE html><html><body>replaced</body></html>"
        action, rel = self.add(
            html_path=page(raw),
            slug="kept",
            date="2026-12-01",
            title="Second",
            summary="Moved.",
        )
        self.assertEqual(action, "updated")
        self.assertEqual(rel, "private/2026-12/kept/index.html")
        self.assertFalse((self.root / "private/2026-11/kept/index.html").exists())
        self.assertEqual((self.root / rel).read_bytes(), raw)
        listed = reports.load_manifest(self.root)
        self.assertEqual([item["slug"] for item in listed], ["kept"])

    def test_remove_clears_the_shelf(self) -> None:
        self.add(slug="kept", visibility="public")
        self.assertTrue((self.root / "reports").exists())
        self.assertIn("A note", (self.root / "index.html").read_text(encoding="utf-8"))
        reports.remove_report(self.root, "kept")
        self.assertFalse((self.root / "reports").exists())
        index = (self.root / "index.html").read_text(encoding="utf-8")
        self.assertIn("Nothing on the shelf.", index)
        self.assertNotIn("A note", index)

    def test_remove_missing_changes_nothing(self) -> None:
        self.add(slug="kept")
        before = (self.root / "reports.json").read_bytes()
        with self.assertRaises(reports.ReportsError):
            reports.remove_report(self.root, "missing")
        self.assertEqual((self.root / "reports.json").read_bytes(), before)

    def test_bad_inputs(self) -> None:
        with self.assertRaises(reports.ReportsError):
            self.add(date="2026-02-31")
        with self.assertRaises(reports.ReportsError):
            self.add(html_path=page(b""))
        with self.assertRaises(reports.ReportsError):
            self.add(html_path=page(b"# a markdown note\n"))
        with self.assertRaises(reports.ReportsError):
            self.add(slug="Not a slug")
        with self.assertRaises(reports.ReportsError):
            self.add(title="   ", summary="ok")
        self.assertFalse((self.root / "reports").exists())

    def test_rebuild_rejects_a_file_with_no_row(self) -> None:
        self.add(slug="kept")
        extra = self.root / "reports/2026-01/orphan/index.html"
        extra.parent.mkdir(parents=True)
        extra.write_bytes(HTML)
        with self.assertRaises(reports.ReportsError):
            reports.rebuild(self.root)

    def test_rebuild_rejects_a_missing_file(self) -> None:
        self.add(slug="kept")
        (self.root / "private/2026-11/kept/index.html").unlink()
        with self.assertRaises(reports.ReportsError):
            reports.rebuild(self.root)

    def test_summary_newlines_become_one_line(self) -> None:
        self.add(summary="One\nline\tof text.", visibility="public")
        index = (self.root / "index.html").read_text(encoding="utf-8")
        self.assertIn("One line of text.", index)

    def test_serve_at_the_site_root(self) -> None:
        reports.rebuild(self.root)
        server = reports.make_server(self.root, 0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        port = server.server_address[1]
        base = f"http://127.0.0.1:{port}"
        try:
            with urllib.request.urlopen(base + "/") as response:
                body = response.read().decode()
                self.assertEqual(response.status, 200)
                self.assertIn("Nothing on the shelf.", body)
                self.assertIn('href="shelf.css"', body)
            with urllib.request.urlopen(base + "/shelf.css") as response:
                self.assertEqual(response.status, 200)
                self.assertIn("Fraunces", response.read().decode())
            with self.assertRaises(urllib.error.HTTPError) as caught:
                urllib.request.urlopen(base + "/missing")
            self.assertEqual(caught.exception.code, 404)
            page = caught.exception.read().decode().lower()
            self.assertIn("not on the shelf", page)
            self.assertIn('<a class="back" href="/">', page)
            self.assertIn('href="/shelf.css"', page)
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

    def test_stage_copies_the_site(self) -> None:
        reports.rebuild(self.root)
        (self.root / "shelf.js").write_text("/* js */\n", encoding="utf-8")
        (self.root / "favicon.svg").write_text("<svg></svg>\n", encoding="utf-8")
        (self.root / ".nojekyll").write_text("", encoding="utf-8")
        (self.root / "_headers").write_text("/\n  Cache-Control: public, max-age=0\n", encoding="utf-8")
        (self.root / "robots.txt").write_text("User-agent: *\nDisallow: /private/\n", encoding="utf-8")
        (self.root / "_routes.json").write_text("{}\n", encoding="utf-8")
        (self.root / "fonts").mkdir()
        (self.root / "fonts/fraunces-latin.woff2").write_bytes(b"wOF2")
        dest = self.root / "_site"
        reports.stage(self.root, dest)
        self.assertTrue((dest / "index.html").is_file())
        self.assertTrue((dest / "_headers").is_file())
        self.assertTrue((dest / "private/index.html").is_file())
        self.assertTrue((dest / "fonts/fraunces-latin.woff2").is_file())
        self.assertFalse((dest / "scripts").exists())
        self.assertFalse((dest / "functions").exists())
        self.assertFalse((dest / "reports.json").exists())

    def test_stage_copies_only_listed_reports(self) -> None:
        self.add(title="Listed", slug="listed", visibility="public")
        (self.root / "shelf.js").write_text("/* js */\n", encoding="utf-8")
        (self.root / "favicon.svg").write_text("<svg></svg>\n", encoding="utf-8")
        (self.root / ".nojekyll").write_text("", encoding="utf-8")
        (self.root / "_headers").write_text("/\n", encoding="utf-8")
        (self.root / "robots.txt").write_text("User-agent: *\n", encoding="utf-8")
        (self.root / "_routes.json").write_text("{}\n", encoding="utf-8")
        (self.root / "fonts").mkdir()
        (self.root / "fonts/fraunces-latin.woff2").write_bytes(b"wOF2")
        (self.root / "reports/2026-11/listed/notes.txt").write_text("stray", encoding="utf-8")
        dest = self.root / "_site"
        reports.stage(self.root, dest)
        self.assertTrue((dest / "reports/2026-11/listed/index.html").is_file())
        self.assertFalse((dest / "reports/2026-11/listed/notes.txt").exists())

    def test_stage_writes_the_catalog_from_the_manifest_not_stale_pages(self) -> None:
        self.add(title="Going private", slug="going-private", visibility="public")
        for name, text in {
            "shelf.js": "/* js */\n", "favicon.svg": "<svg></svg>\n", ".nojekyll": "",
            "_headers": "/\n", "robots.txt": "User-agent: *\n", "_routes.json": "{}\n",
        }.items():
            (self.root / name).write_text(text, encoding="utf-8")
        (self.root / "fonts").mkdir()
        (self.root / "fonts/fraunces-latin.woff2").write_bytes(b"wOF2")
        stale_index = (self.root / "index.html").read_text(encoding="utf-8")
        stale_sitemap = (self.root / "sitemap.xml").read_text(encoding="utf-8")
        self.assertIn("going-private", stale_index)
        # A move to private that saved the manifest but stopped before the
        # catalog was rewritten: the checkout still has the public pages.
        self.add(title="Going private", slug="going-private", visibility="private")
        (self.root / "index.html").write_text(stale_index, encoding="utf-8")
        (self.root / "sitemap.xml").write_text(stale_sitemap, encoding="utf-8")
        dest = self.root / "_site"
        reports.stage(self.root, dest)
        self.assertNotIn("going-private", (dest / "index.html").read_text(encoding="utf-8"))
        self.assertNotIn("going-private", (dest / "sitemap.xml").read_text(encoding="utf-8"))
        self.assertIn("going-private", (dest / "private/index.html").read_text(encoding="utf-8"))

    def test_an_interrupted_move_can_be_finished_by_running_add_again(self) -> None:
        self.add(title="Moving", slug="moving", visibility="public")
        public = self.root / "reports/2026-11/moving/index.html"
        private = self.root / "private/2026-11/moving/index.html"
        private.parent.mkdir(parents=True)
        shutil.copyfile(public, private)
        with self.assertRaises(reports.ReportsError):
            reports.rebuild(self.root)
        self.add(title="Moving", slug="moving", visibility="private")
        self.assertFalse(public.exists())
        self.assertTrue(private.is_file())
        self.assertEqual(reports.rebuild(self.root), 1)

    def test_add_refuses_a_link_at_the_new_path(self) -> None:
        self.add(title="Secret", slug="secret", visibility="private")
        secret = self.root / "private/2026-11/secret/index.html"
        before = secret.read_bytes()
        linked = self.root / "reports/2026-11/trap"
        linked.mkdir(parents=True)
        (linked / "index.html").symlink_to(secret)
        with self.assertRaisesRegex(reports.ReportsError, "passes through a link"):
            self.add(title="Trap", slug="trap", visibility="public")
        self.assertEqual(secret.read_bytes(), before)

    def test_manifest_write_leaves_no_temporary_file(self) -> None:
        self.add(title="Kept", slug="kept", visibility="public")
        self.assertEqual(list(self.root.glob(".reports.json*")), [])
        self.assertEqual(len(reports.load_manifest(self.root)), 1)

    def test_a_planted_manifest_temporary_file_is_not_followed(self) -> None:
        outside = self.root / "outside.txt"
        outside.write_text("untouched\n", encoding="utf-8")
        (self.root / ".reports.json.tmp").symlink_to(outside)
        self.add(title="Kept", slug="kept", visibility="public")
        self.assertEqual(outside.read_text(encoding="utf-8"), "untouched\n")
        self.assertEqual(len(reports.load_manifest(self.root)), 1)

    def test_a_failed_write_keeps_the_only_copy_whole(self) -> None:
        self.add(title="Moving", slug="moving", visibility="public")
        public = self.root / "reports/2026-11/moving/index.html"
        private = self.root / "private/2026-11/moving/index.html"
        private.parent.mkdir(parents=True)
        shutil.copyfile(public, private)
        shutil.rmtree(public.parent)
        before = private.read_bytes()

        def broken(_fd):
            raise OSError("disk went away")

        original = reports.os.fsync
        reports.os.fsync = broken
        try:
            with self.assertRaises(OSError):
                self.add(html_path=private, title="Moving", slug="moving", visibility="private")
        finally:
            reports.os.fsync = original
        self.assertEqual(private.read_bytes(), before)
        self.assertEqual(list(private.parent.glob(".index.html.*")), [])
        self.add(html_path=private, title="Moving", slug="moving", visibility="private")
        self.assertEqual(private.read_bytes(), before)

    def test_a_second_command_on_the_same_checkout_is_refused(self) -> None:
        try:
            import fcntl  # noqa: F401
        except ImportError:
            self.skipTest("shelf_lock takes no lock without fcntl")
        with reports.shelf_lock(self.root):
            with self.assertRaisesRegex(reports.ReportsError, "another reports.py command"):
                with reports.shelf_lock(self.root):
                    pass
        with reports.shelf_lock(self.root):
            pass

    def test_remove_refuses_a_linked_slug_folder(self) -> None:
        self.add(title="Other", slug="other", visibility="public")
        self.add(title="Linked", slug="linked", visibility="public")
        other = self.root / "reports/2026-11/other"
        linked = self.root / "reports/2026-11/linked"
        shutil.rmtree(linked)
        linked.symlink_to(other, target_is_directory=True)
        with self.assertRaisesRegex(reports.ReportsError, "passes through a link"):
            reports.remove_report(self.root, "linked")
        self.assertTrue((other / "index.html").is_file())

    def test_preview_serves_a_staged_copy_not_the_checkout(self) -> None:
        self.add(title="Open", slug="open", visibility="public")
        for name in ("shelf.js", "favicon.svg", ".nojekyll", "_headers", "robots.txt", "_routes.json"):
            (self.root / name).write_text("x\n", encoding="utf-8")
        (self.root / "fonts").mkdir()
        (self.root / "fonts/fraunces-latin.woff2").write_bytes(b"wOF2")
        (self.root / ".git").mkdir()
        (self.root / ".git/config").write_text("[core]\n", encoding="utf-8")
        seen = {}

        def fake(site, port):
            seen["git"] = (site / ".git").exists()
            seen["report"] = (site / "reports/2026-11/open/index.html").is_file()
            seen["site"] = site

        original = reports.serve_folder
        reports.serve_folder = fake
        try:
            reports.serve(self.root, 0)
        finally:
            reports.serve_folder = original
        self.assertEqual(seen["git"], False)
        self.assertEqual(seen["report"], True)
        self.assertFalse(seen["site"].exists())

    def test_a_move_whose_old_copy_is_gone_finishes_from_the_new_copy(self) -> None:
        self.add(title="Moving", slug="moving", visibility="public")
        public = self.root / "reports/2026-11/moving/index.html"
        private = self.root / "private/2026-11/moving/index.html"
        private.parent.mkdir(parents=True)
        shutil.copyfile(public, private)
        shutil.rmtree(public.parent)
        self.add(html_path=private, title="Moving", slug="moving", visibility="private")
        self.assertTrue(private.is_file())
        self.assertEqual(reports.load_manifest(self.root)[0]["path"], "private/2026-11/moving/index.html")
        self.assertEqual(reports.rebuild(self.root), 1)

    def test_a_repeated_remove_finishes_after_the_pages_were_written(self) -> None:
        self.add(title="Going", slug="going", visibility="public")
        shutil.rmtree(self.root / "reports/2026-11/going")
        reports.write_pages(self.root, [])
        reports.remove_report(self.root, "going")
        self.assertEqual(reports.load_manifest(self.root), [])
        self.assertNotIn("going", (self.root / "index.html").read_text(encoding="utf-8"))

    def test_stage_refuses_a_linked_report_folder(self) -> None:
        self.add(title="Open", slug="open", visibility="public")
        self.add(title="Secret", slug="secret", visibility="private")
        for name in ("shelf.js", "favicon.svg", ".nojekyll", "_headers", "robots.txt", "_routes.json"):
            (self.root / name).write_text("x\n", encoding="utf-8")
        (self.root / "fonts").mkdir()
        (self.root / "fonts/fraunces-latin.woff2").write_bytes(b"wOF2")
        public_folder = self.root / "reports/2026-11/open"
        shutil.rmtree(public_folder)
        public_folder.symlink_to(self.root / "private/2026-11/secret", target_is_directory=True)
        dest = self.root / "_site"
        with self.assertRaisesRegex(reports.ReportsError, "passes through a link"):
            reports.stage(self.root, dest)
        self.assertFalse((dest / "reports/2026-11/open/index.html").exists())


    def test_public_page_omits_private_reports(self) -> None:
        self.add(
            title="Daily brief",
            date="2026-11-02",
            type_name="Brief",
            summary="A public line.",
            visibility="public",
        )
        self.add(
            title="Job search notes",
            date="2026-11-03",
            type_name="Job search",
            summary="Keep this off the public page.",
            slug="job-search-notes",
            visibility="private",
        )
        public = (self.root / "index.html").read_text(encoding="utf-8")
        private = (self.root / "private/index.html").read_text(encoding="utf-8")
        sitemap = (self.root / "sitemap.xml").read_text(encoding="utf-8")
        filters = (self.root / "filters.css").read_text(encoding="utf-8")
        self.assertIn("Daily brief", public)
        self.assertIn('href="reports/2026-11/daily-brief/"', public)
        for secret in ("Job search notes", "Keep this off the public page.", "job-search-notes", "/private/"):
            self.assertNotIn(secret, public)
            self.assertNotIn(secret, sitemap)
            self.assertNotIn(secret, filters)
        self.assertIn("Job search notes", private)
        self.assertIn("Daily brief", private)
        self.assertIn('href="2026-11/job-search-notes/"', private)
        self.assertIn('href="../reports/2026-11/daily-brief/"', private)
        self.assertIn("https://reports.ksprashu.dev/reports/2026-11/daily-brief/", sitemap)
        self.assertNotIn("private", sitemap.lower())
        self.assertNotIn('data-kind="job-search"', filters)
        self.assertIn('data-kind="job-search"', (self.root / "private/filters.css").read_text(encoding="utf-8"))
        self.assertIn('content="noindex"', private)
        self.assertNotIn('content="noindex"', public)

    def test_missing_visibility_defaults_to_private(self) -> None:
        self.add(title="Unmarked note", slug="unmarked")
        data = json.loads((self.root / "reports.json").read_text(encoding="utf-8"))
        self.assertEqual(data["reports"][0]["visibility"], "private")
        self.assertEqual(data["reports"][0]["path"], "private/2026-11/unmarked/index.html")
        del data["reports"][0]["visibility"]
        (self.root / "reports.json").write_text(json.dumps(data), encoding="utf-8")
        reports.rebuild(self.root)
        data = json.loads((self.root / "reports.json").read_text(encoding="utf-8"))
        self.assertEqual(data["reports"][0]["visibility"], "private")
        public = (self.root / "index.html").read_text(encoding="utf-8")
        self.assertNotIn("Unmarked note", public)

    def test_public_report_without_visibility_is_refused(self) -> None:
        self.add(title="Open note", slug="open-note", visibility="public")
        data = json.loads((self.root / "reports.json").read_text(encoding="utf-8"))
        del data["reports"][0]["visibility"]
        (self.root / "reports.json").write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaisesRegex(reports.ReportsError, "no visibility"):
            reports.rebuild(self.root)

    def test_null_fields_are_missing(self) -> None:
        self.add(slug="kept")
        data = json.loads((self.root / "reports.json").read_text(encoding="utf-8"))
        data["reports"][0]["title"] = None
        (self.root / "reports.json").write_text(json.dumps(data), encoding="utf-8")
        with self.assertRaisesRegex(reports.ReportsError, "missing title"):
            reports.rebuild(self.root)

    def test_types_share_one_filter(self) -> None:
        self.add(title="One", slug="one", type_name="Brief", visibility="public")
        self.add(title="Two", slug="two", type_name="Brief", visibility="public")
        self.add(title="Three", slug="three", type_name="All", visibility="public")
        index = (self.root / "index.html").read_text(encoding="utf-8")
        self.assertEqual(index.count('id="kind-all"'), 1)
        self.assertEqual(index.count('data-kind="brief"'), 2)
        self.assertNotIn("brief-2", index)

    def test_case_only_types_are_stable(self) -> None:
        self.assertEqual(reports.kind_for(["note", "Note"]), reports.kind_for(["Note", "note"]))
        self.assertEqual(reports.kind_for(["note", "Note"]), {"Note": "note", "note": "note-2"})

    def test_public_row_without_visibility_can_move_to_private(self) -> None:
        self.add(title="Open note", slug="open-note", visibility="public")
        data = json.loads((self.root / "reports.json").read_text(encoding="utf-8"))
        del data["reports"][0]["visibility"]
        (self.root / "reports.json").write_text(json.dumps(data), encoding="utf-8")
        self.add(
            html_path=self.root / "reports/2026-11/open-note/index.html",
            title="Open note",
            slug="open-note",
            visibility="private",
        )
        self.assertFalse((self.root / "reports").exists())
        self.assertEqual(reports.rebuild(self.root), 1)

    def test_long_title_gets_a_short_slug(self) -> None:
        title = "A very long report title " * 6
        _, rel = self.add(title=title.strip())
        slug = rel.split("/")[2]
        self.assertLessEqual(len(slug), reports.SLUG_MAX)
        self.assertFalse(slug.endswith("-"))

    def test_add_keeps_normalized_rows(self) -> None:
        self.add(title="Unmarked", slug="unmarked")
        data = json.loads((self.root / "reports.json").read_text(encoding="utf-8"))
        del data["reports"][0]["visibility"]
        (self.root / "reports.json").write_text(json.dumps(data), encoding="utf-8")
        self.add(title="Second", slug="second")
        data = json.loads((self.root / "reports.json").read_text(encoding="utf-8"))
        self.assertEqual({item["visibility"] for item in data["reports"]}, {"private"})

    def test_visibility_change_moves_the_file(self) -> None:
        self.add(slug="kept", visibility="private", title="First")
        action, rel = self.add(slug="kept", visibility="public", title="First")
        self.assertEqual(action, "updated")
        self.assertEqual(rel, "reports/2026-11/kept/index.html")
        self.assertFalse((self.root / "private/2026-11/kept/index.html").exists())
        self.assertIn("First", (self.root / "index.html").read_text(encoding="utf-8"))

    def test_bad_visibility_is_rejected(self) -> None:
        with self.assertRaises(reports.ReportsError):
            self.add(visibility="secret")
        self.assertFalse((self.root / "reports").exists())

    def test_crawler_rules_cover_private(self) -> None:
        root = Path(__file__).resolve().parent.parent
        headers = (root / "_headers").read_text(encoding="utf-8")
        robots = (root / "robots.txt").read_text(encoding="utf-8")
        routes = (root / "_routes.json").read_text(encoding="utf-8")
        self.assertIn("/private/*", headers)
        self.assertIn("X-Robots-Tag: noindex", headers)
        self.assertIn("Cache-Control: private, no-store", headers)
        self.assertIn("Disallow: /private/", robots)
        self.assertIn("/private/*", routes)


if __name__ == "__main__":
    unittest.main()
