# Reports

Public reports by Prashanth K S, published at <https://reports.ksprashu.dev/>.

The page is a directory. Each report is one HTML file. A small Python script adds a report, removes a report, and rewrites the directory. Cloudflare Pages publishes `main`. GitHub does not.

Nothing of his is in the repository yet. The directory opens empty, and it stays empty until a report is marked Public.

## Cloudflare Pages

Create a Pages project from this repository and use these settings.

| Setting | Value |
| --- | --- |
| Production branch | `main` |
| Framework preset | None |
| Build command | `python3 scripts/reports.py rebuild && python3 scripts/reports.py stage _site` |
| Build output directory | `_site` |
| Custom domain | `reports.ksprashu.dev` |

The build command rewrites the directory from `reports.json`, then copies the site into `_site`. That folder is the site root, so the shelf is served at `/`. The script, the tests, and this README are not in `_site`.

A build command of none also serves the page, if the output directory is the repository root (`/`). The pages are already committed. Use `_site` so the published site is only the shelf.

`_headers` is copied into `_site`. It tells browsers to revalidate HTML on every visit, to keep `shelf.css`, `shelf.js`, and the icon for a week, and to keep the font files for a year. The stylesheet and the script are not fingerprinted, so a week is as long as they should sit.

Cloudflare shows the DNS record for `reports.ksprashu.dev` when the custom domain is added. That record is separate from the records that already point `ksprashu.dev` at the personal site. Do not attach this project to `ksprashu.dev` itself, and do not turn on GitHub Pages for this repository.

## How the files are arranged

```
index.html                                     the directory, rewritten by the script
404.html                                       the missing page, rewritten by the script
shelf.css                                      the styles, rewritten by the script
shelf.js                                       light and dark, and clicking a row
_headers                                       cache rules for Cloudflare Pages
reports.json                                   the manifest
reports/<yyyy-mm>/<slug>/index.html            one report, copied as it arrived
```

A report's HTML is stored as it arrived. The script does not open it and does not change it.

`reports.json` is a list. Each item has `title`, `date`, `type`, `summary`, `slug`, and `path`. `path` is the file inside this repository, for example `reports/2026-11/some-slug/index.html`. Newest first.

Links in the pages are relative (`shelf.css`, `reports/2026-11/some-slug/`), because the site is the root of `reports.ksprashu.dev`. The public address of that example is:

<https://reports.ksprashu.dev/reports/2026-11/some-slug/>

The look of the page lives in `scripts/shelf.css`. Run `python3 scripts/reports.py rebuild` after changing it.

## What the Reports Bot does

Publish, from a checkout of `main`:

1. Write the finished report to one HTML file anywhere on disk. It should be a whole document, with a doctype or an `<html>` tag. Leave the file as it should appear. The script copies the bytes.
2. Run:

```bash
python3 scripts/reports.py add path/to/report.html \
  --title "The title" \
  --date 2026-11-28 \
  --type Briefing \
  --summary "One sentence."
```

`--date` is a calendar day, written `YYYY-MM-DD`. `--type` is a short label, up to 48 characters. `--summary` is one line, up to 400 characters. Newlines in the summary are folded into spaces. The slug is made from the title. Pass `--slug some-slug` when the address should not be taken from the title. A slug is lowercase words and numbers, joined by hyphens, at most 80 characters. The slug is the identity of the report.

3. The script copies the HTML to `reports/<yyyy-mm>/<slug>/index.html`, updates `reports.json`, and rewrites `index.html`, `404.html`, and `shelf.css`.
4. If that slug is already on the shelf, the same command replaces it. A new date moves the file to the new month and deletes the old folder.
5. Commit the files the script changed, including any it deleted, and push to `main`.

```bash
git add -A -- index.html 404.html shelf.css reports.json reports
git commit -m "Publish: The title"
git push origin main
```

Cloudflare Pages then builds `main` and publishes `_site`.

Take a report down:

```bash
python3 scripts/reports.py remove some-slug
```

Then commit and push the same way. The script deletes that report's folder, drops its row, and rewrites the directory. If the slug is not on the shelf, the command fails and changes nothing.

Do not edit `index.html`, `404.html`, or `shelf.css` by hand. The next rebuild replaces them. To change the list, use `add` or `remove`.

## Checking it yourself

The script uses the Python standard library. Nothing to install.

```bash
python3 scripts/reports.py rebuild
python3 scripts/reports.py serve
```

Open <http://127.0.0.1:8000/>. That is the site root, the same shape as `reports.ksprashu.dev`. Ctrl-C stops the server.

`python3 scripts/test_reports.py` runs the checks.

## What GitHub does

`.github/workflows/check.yml` runs on a pull request and on a push to `main`.

It runs the tests, rebuilds the directory from `reports.json`, and fails if that rewrite changed a file that was not committed. A hand-edited index, or a report file with no manifest row, does not pass.

It does not deploy. Publishing is Cloudflare Pages, from `main`, into `_site`. There is no analytics and no secret.
