# Reports

Reports by Prashanth K S, published at <https://reports.ksprashu.dev/>.

The site is one shelf with two kinds of report. A public report is listed on the front page. A private report is filed under `/private/` and is not linked from the front page or the sitemap. Cloudflare Access, set up in the dashboard, is what signs a person in. This repository also refuses `/private/` when that sign-in header is missing.

Nothing of his is in the repository yet. Both directories open empty.

## Cloudflare Pages

Create a Pages project from this repository and use these settings.

| Setting | Value |
| --- | --- |
| Production branch | `main` |
| Root directory | repository root |
| Framework preset | None |
| Build command | `python3 scripts/reports.py rebuild && python3 scripts/reports.py stage _site` |
| Build output directory | `_site` |
| Custom domain | `reports.ksprashu.dev` |

The build command rewrites the directory from `reports.json`, then copies the site into `_site`. That folder is the site root, so the shelf is served at `/`. The script, the tests, and this README are not in `_site`.

Leave the Pages root directory as the repository root. `functions/` has to sit there, beside the build output, or Cloudflare never runs it. Do not set the root directory to `_site`.

`_headers` is copied into `_site`. It tells browsers to revalidate HTML on every visit, to keep `shelf.css`, `shelf.js`, and the icon for a week, and to keep the font files for a year. The stylesheet and the script are not fingerprinted, so a week is as long as they should sit. Everything under `/private/` is sent `X-Robots-Tag: noindex` and `Cache-Control: private, no-store`.

`robots.txt` disallows `/private/`. `functions/private/_middleware.js` answers 403 for `/private/` and everything under it unless the request carries a valid Cloudflare Access token in its `Cf-Access-Jwt-Assertion` header. It checks the token's signature against the team's published keys, and checks its issuer, audience and expiry, so a request that reaches the site another way, such as the `*.pages.dev` address, cannot get in with a made-up header. Cloudflare Access, configured separately in the dashboard, is what signs the person in.

The check needs two environment variables on the Pages project. If either is missing, every `/private/` request is refused.

| Variable | Value |
| --- | --- |
| `ACCESS_TEAM_DOMAIN` | `https://<team>.cloudflareaccess.com`, the Zero Trust team domain |
| `ACCESS_AUD` | the Application Audience (AUD) tag of the Access application for `/private/` |

This repository must be private before any private report is committed. Cloudflare Access guards the website, not the source: in a public repository anyone could read `private/` on GitHub, and its history keeps a report even after it is removed. Cloudflare Pages builds from a private repository the same way. `_routes.json` limits that function to `/private/`, so the public pages stay static files.

Cloudflare shows the DNS record for `reports.ksprashu.dev` when the custom domain is added. That record is separate from the records that already point `ksprashu.dev` at the personal site. Do not attach this project to `ksprashu.dev` itself, and do not turn on GitHub Pages for this repository.

## What may be public

A daily brief may be public. A job search, a comparison, or a personal report is private. Nothing Google-internal or confidential is ever public. If a report is not clearly a daily brief, publish it with `--visibility private`.

A public report is served from the same address as the private shelf, and its HTML is published as it arrived. A script inside a public report could therefore read private pages in the browser of someone who is signed in to Access. Only publish a public report that you or one of your own agents made, never HTML from somewhere else.

## How the files are arranged

```
index.html                                     public directory, rewritten by the script
private/index.html                             every report, rewritten by the script
404.html                                       the missing page, rewritten by the script
shelf.css                                      the styles, rewritten by the script
filters.css                                    public type filters, rewritten by the script
private/filters.css                            every type, rewritten by the script
sitemap.xml                                    public addresses only, rewritten by the script
shelf.js                                       light and dark, and clicking a row
robots.txt                                     disallows /private/
_headers                                       cache rules, and noindex on /private/
_routes.json                                   runs the Access check only on /private/
functions/private/_middleware.js               403 unless the Access token is valid
reports.json                                   the manifest (kept in the repository, not published)
reports/<yyyy-mm>/<slug>/index.html            one public report, copied as it arrived
private/<yyyy-mm>/<slug>/index.html            one private report, copied as it arrived
```

A report's HTML is stored as it arrived. The script does not open it and does not change it.

`reports.json` is an object with one key, `reports`, whose value is a list: `{"reports": [ ... ]}`. Each item in that list has `title`, `date`, `type`, `summary`, `slug`, `path`, and `visibility`. `visibility` is `public` or `private`. If it is missing on a report filed under `private/`, the next rebuild treats the report as private and writes the field. If it is missing on a report filed under `reports/`, the rebuild stops and names the report, so a public report is never quietly hidden. To keep it public, set the field to `public` and rebuild. To make it private, move it with `add` instead of editing the field, because the file has to move too: run `python3 scripts/reports.py add reports/<yyyy-mm>/<slug>/index.html --title "<title>" --date <yyyy-mm-dd> --type "<type>" --summary "<summary>" --slug <slug> --visibility private`, filling in the report's existing title, date, type and summary from its row. The script copies the file to `private/`, deletes the old folder and rewrites the row. If more than one public report is missing the field, `add` refuses each move until the others are valid, so first set `visibility` to `public` on every affected row, then run `add --visibility private` for each one that should become private. Do not publish while that repair is half done, because the reports you mean to hide are still public at that point. `path` is the file inside this repository. A public report is `reports/2026-11/some-slug/index.html`. A private report is `private/2026-11/some-slug/index.html`. Newest first.

The public page and the sitemap list public reports only. They do not link to `/private/` and they do not name a private report. The page at `/private/` lists every report.

Links in the pages are relative (`shelf.css`, `reports/2026-11/some-slug/`), because the site is the root of `reports.ksprashu.dev`. The public address of that example is:

<https://reports.ksprashu.dev/reports/2026-11/some-slug/>

A private report with the same slug is:

<https://reports.ksprashu.dev/private/2026-11/some-slug/>

The look of the page lives in `scripts/shelf.css`. Run `python3 scripts/reports.py rebuild` after changing it.

## What the Reports Bot does

Publish, from a checkout of `main`:

1. Write the finished report to one HTML file anywhere on disk. It should be a whole document, with a doctype or an `<html>` tag. Leave the file as it should appear. The script copies the bytes.
2. Run one of these. Omit `--visibility`, or pass `private`, for a private report. Pass `public` only when the rule above says the report may be public.

```bash
python3 scripts/reports.py add path/to/report.html \
  --title "The title" \
  --date 2026-11-28 \
  --type Brief \
  --summary "One sentence." \
  --visibility public
```

```bash
python3 scripts/reports.py add path/to/report.html \
  --title "The title" \
  --date 2026-11-28 \
  --type "Job search" \
  --summary "One sentence." \
  --visibility private
```

`--date` is a calendar day, written `YYYY-MM-DD`. `--type` is a short label, up to 48 characters. `--summary` is one line, up to 400 characters. Newlines in the summary are folded into spaces. The slug is made from the title. Pass `--slug some-slug` when the address should not be taken from the title. A slug is lowercase words and numbers, joined by hyphens, at most 80 characters. The slug is the identity of the report. `--visibility` is `public` or `private`. Leaving it out files the report as private.

3. A public report is copied to `reports/<yyyy-mm>/<slug>/index.html` and appears on `/` and in `sitemap.xml`. A private report is copied to `private/<yyyy-mm>/<slug>/index.html` and appears only on `/private/`. Either command updates `reports.json` and rewrites both directory pages, `404.html`, `shelf.css`, `filters.css`, `private/filters.css`, and `sitemap.xml`.
4. If that slug is already on the shelf, the same command replaces it. A new date moves the file to the new month and deletes the old folder. Changing `--visibility` moves the file between `reports/` and `private/` and deletes the old path.
5. Commit the files the script changed, including any it deleted, and push to `main`.

```bash
git add -A -- index.html 404.html shelf.css scripts/shelf.css filters.css sitemap.xml reports.json private
if [ -e reports ] || [ -n "$(git ls-files reports)" ]; then git add -A -- reports; fi
git commit -m "Publish: The title"
git push origin main
```

Cloudflare Pages then builds `main` and publishes `_site`.

Take a report down:

```bash
python3 scripts/reports.py remove some-slug
```

Then commit and push the same way. The script deletes that report's folder, drops its row, and rewrites the directory. If the slug is not on the shelf, the command fails and changes nothing.

Run one command at a time on a checkout. A second `add`, `remove`, `rebuild`, or `stage` started while one is still running stops with an error and changes nothing, so two runs cannot save stale copies of `reports.json` over each other.

If `add` or `remove` stops partway, for example when the machine shuts down, run the same command again, but only straight away, on the same checkout, and only when you know nobody has run another command on that report since. A later change can be hidden from `git diff reports.json`, for example when it is staged or keeps the same row, and repeating yours would undo it, for example by making a report public again after someone made it private. If you are not sure, do not repeat it; check the row and files by hand instead.

- A repeated `remove` finishes a takedown that stopped before `reports.json` was saved. Before repeating one, run `git diff reports.json`: if that slug's row is already gone, the earlier run finished, and a repeat could take down a different report that has since reused the slug. If it answers "no report with slug", the earlier run had already finished: run `git status` and check that the report's folder is deleted and `reports.json` changed, then publish.
- A repeated `add` finishes a move. If the file you gave it was the old copy and it is already gone, give it the new copy instead, for example `private/<yyyy-mm>/<slug>/index.html` with the same flags.

The script writes each report and `reports.json` to a temporary file and swaps it in, so a stop never leaves either one empty or half written, even when the file you gave `add` is the one being replaced. After an interrupted `add` or `remove`, do not publish until the repeated command has succeeded, or the `git status` check above shows the takedown finished.

If `reports.json` is ever broken anyway, for example by a hand edit, rebuild it from the last commit and then replay your uncommitted changes. Do not publish until the last step passes.

1. Keep the broken copy, because it holds the rows you added or changed since the last commit: `cp reports.json reports.json.bak`. Make a folder that only you can read for the copies the next steps keep: `mkdir -m 700 ~/report-recovery`. Step 2 drops staged copies, so first save any report whose staged copy differs from the file on disk: for each path that `git diff --name-only -- reports private` lists, run `git show :<path> > ~/report-recovery/<slug>.staged.html`.
2. Unstage everything under the shelf, so staged and unstaged changes are handled alike. This leaves your files as they are: `git reset -q -- reports.json reports private`.
3. Restore the manifest from the last commit: `git checkout HEAD -- reports.json`. Keep `reports.json.bak` until the last step.
4. Bring back any committed report file that a remove or a move deleted since then, and nothing else: `git ls-files --deleted -- reports private | xargs -r git checkout --`.
5. List the report files the committed manifest does not know about: `git ls-files --others --exclude-standard -- reports private`. Move each one out of the repository to a folder that only you can read, because a private report must not end up anywhere shared. Every report file is called `index.html`, so name each copy after its slug, for example `mv private/2026-11/some-slug/index.html ~/report-recovery/some-slug.html`.
6. Run `python3 scripts/reports.py rebuild`. It should now pass, because the files match the committed manifest.
7. Replay your changes one at a time, comparing the two manifests with `git diff --no-index reports.json reports.json.bak`:
   - For each row that is new in `reports.json.bak` or differs from the committed one, run `add` with that row's title, date, type, summary, slug, and visibility. Give it the copy you mean to publish. If that slug has more than one copy (a staged copy from step 1, a moved copy from step 5, or the file at the row's committed path), open each and pick the one approved for that visibility; neither the staged nor the working copy is newer by default.
   - For each row that matches the committed one but has a staged copy saved in step 1, compare that saved copy with the file on disk and keep the one approved for that row's visibility. If you keep the saved copy, run `add` with it and that row's title, date, type, summary, slug, and visibility.
   - For each row that is in `reports.json` but not in `reports.json.bak`, run `remove <slug>` only if you know for certain that you meant to take that report down since the last commit, because you ran `remove` for that slug yourself. Nothing in the files proves it: a broken backup can lose rows or be empty by accident, and step 4 also brings back files that a date or visibility change deleted. If you are not sure, leave the report up and ask whoever runs the shelf.
   - Before you publish, also replay any change you know you made that the backup does not show, because a broken backup can lose rows. The one that matters most is a report you made private: if its row is missing from the backup, step 4 has brought back its public copy, so run `add` with `private` visibility and the private copy you saved. Treat a report you made public the same way.
8. Run `rebuild` once more. When it passes and every change above is replayed, delete `reports.json.bak`, the staged copies, and the moved copies, then publish. Until then, keep all of them.

Do not edit `index.html`, `404.html`, `shelf.css`, `filters.css`, `private/index.html`, `private/filters.css`, or `sitemap.xml` by hand. The next rebuild replaces them. To change the list, use `add` or `remove`.

## Checking it yourself

The script uses the Python standard library. Nothing to install.

```bash
python3 scripts/reports.py rebuild
python3 scripts/reports.py serve
```

Open <http://127.0.0.1:8000/> for the public directory and <http://127.0.0.1:8000/private/> for every report. That is the site root, the same shape as `reports.ksprashu.dev`. Ctrl-C stops the server.

`serve` stages the site into a temporary folder first and serves only that copy, the same files Cloudflare Pages gets. A report open in the preview cannot reach `.git` or anything else in your checkout. Stop and start it again to see a change.

This preview is a plain file server. It does not apply Cloudflare Access, so `/private/` is readable on your own machine. On `reports.ksprashu.dev`, `/private/` answers 403 until the request carries a valid Access token.

`python3 scripts/test_reports.py` runs the checks. `node scripts/test_middleware.mjs` checks the 403.

## What GitHub does

`.github/workflows/check.yml` runs on a pull request and on a push to `main`.

It runs the tests, including the Access middleware, rebuilds the directory from `reports.json`, and fails if that rewrite changed a file that was not committed. A hand-edited index, or a report file with no manifest row, does not pass.

It does not deploy. Publishing is Cloudflare Pages, from `main`, into `_site`. There is no analytics and no secret.
