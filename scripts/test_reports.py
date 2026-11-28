#!/usr/bin/env python3
"""Checks for the reports shelf. Uses the standard library only."""

from __future__ import annotations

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
        )
        self.assertEqual(action, "added")
        self.assertEqual(rel, "reports/2026-09/older-note/index.html")
        self.assertEqual((self.root / rel).read_bytes(), raw)

        self.add(title="Newer note", date="2026-11-28", type_name="Note", summary="The newer one.")
        index = (self.root / "index.html").read_text(encoding="utf-8")
        self.assertLess(index.index("Newer note"), index.index("Older note"))
        self.assertIn('href="reports/2026-11/newer-note/"', index)
        self.assertNotIn('href="/', index)
        self.assertIn("28 Nov 2026", index)
        self.assertIn("14 Sep 2026", index)
        self.assertIn(">Briefing<", index)
        self.assertIn("The older one.", index)
        css = (self.root / "shelf.css").read_text(encoding="utf-8")
        self.assertIn('[data-kind="briefing"]', css)
        self.assertIn('[data-kind="note"]', css)

    def test_html_in_the_title_is_escaped(self) -> None:
        self.add(title='A <script>alert(1)</script>', summary="Safe & sound.")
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
        self.assertEqual(rel, "reports/2026-12/kept/index.html")
        self.assertFalse((self.root / "reports/2026-11/kept/index.html").exists())
        self.assertEqual((self.root / rel).read_bytes(), raw)
        listed = reports.load_manifest(self.root)
        self.assertEqual([item["slug"] for item in listed], ["kept"])

    def test_remove_clears_the_shelf(self) -> None:
        self.add(slug="kept")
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
        (self.root / "reports/2026-11/kept/index.html").unlink()
        with self.assertRaises(reports.ReportsError):
            reports.rebuild(self.root)

    def test_summary_newlines_become_one_line(self) -> None:
        self.add(summary="One\nline\tof text.")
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
            self.assertIn('href="./"', page)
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
        (self.root / "fonts").mkdir()
        (self.root / "fonts/fraunces-latin.woff2").write_bytes(b"wOF2")
        dest = self.root / "_site"
        reports.stage(self.root, dest)
        self.assertTrue((dest / "index.html").is_file())
        self.assertTrue((dest / "_headers").is_file())
        self.assertTrue((dest / "fonts/fraunces-latin.woff2").is_file())
        self.assertFalse((dest / "scripts").exists())


if __name__ == "__main__":
    unittest.main()
