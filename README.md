# Reports

Public reports by Prashanth K S.

The page is a directory. Each report is one HTML file. A small Python script adds a report, removes a report, and rewrites the directory. GitHub Actions publishes the result with GitHub Pages.

Nothing of his is in the repository yet. The directory opens empty, and it stays empty until a report is marked Public.

## Where the site actually appears

This was checked on 28 November 2026, before the shelf was built.

`ksprashu.dev` is not served by the user site `ksprashu/ksprashu.github.io`. It is the custom domain of the project repository `ksprashu/ksprashu.dev`. The user site has no custom domain. It still serves the old journal at <https://ksprashu.github.io/>.

GitHub Pages hangs other project sites off a custom domain only when that domain is set on the user site, or on an organisation site. A domain set on one project does not spread to the others. Two sites already show this. <https://ksprashu.github.io/public-talks/> is the talks project. <https://ksprashu.dev/public-talks/> is the personal site's own missing page.

So this repository, once Pages is turned on, will be at:

<https://ksprashu.github.io/reports/>

It will not show up at <https://ksprashu.dev/reports>. That address will keep returning the personal site's missing page. No setting on this repository changes that, and no DNS change is waiting to be made. The address records for `ksprashu.dev` already point at GitHub Pages.

Do not add a CNAME file here. That would try to give this project its own hostname, and `ksprashu.dev` is already taken by the other repository.

To have `https://ksprashu.dev/reports` later, the custom domain has to move onto the user site, and the personal homepage has to move with it. Otherwise `ksprashu.dev` would start serving the old journal. That work is in other repositories, and it is not done here. The steps, when you want them:

1. Publish the current personal site from `ksprashu/ksprashu.github.io`.
2. On `ksprashu/ksprashu.dev`, open Settings, then Pages, and remove the custom domain.
3. On `ksprashu/ksprashu.github.io`, open Settings, then Pages, and set the custom domain to `ksprashu.dev`. Turn on HTTPS.
4. Leave this repository without a custom domain.

DNS does not need to change for that. `www.ksprashu.dev` already points at `ksprashu.github.io`.

## How the files are arranged

```
index.html                                     the directory, rewritten by the script
404.html                                       the missing page, rewritten by the script
shelf.css                                      the styles, rewritten by the script
shelf.js                                       light and dark, and clicking a row
reports.json                                   the manifest
reports/<yyyy-mm>/<slug>/index.html            one report, copied as it arrived
```

A report's HTML is stored as it arrived. The script does not open it and does not change it.

`reports.json` is a list. Each item has `title`, `date`, `type`, `summary`, `slug`, and `path`. `path` is the file inside this repository, for example `reports/2026-11/some-slug/index.html`. Newest first.

The site itself is served from `/reports/`, and the file sits in a `reports/` folder, so the public address of that example is:

<https://ksprashu.github.io/reports/reports/2026-11/some-slug/>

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

Open <http://127.0.0.1:8000/reports/>. That is the same path GitHub Pages will use. Ctrl-C stops the server.

`python3 scripts/test_reports.py` runs the checks.

## What GitHub does on a push

`.github/workflows/pages.yml` runs on a pull request and on a push to `main`.

On every pull request it runs the tests, rebuilds the directory from `reports.json`, and fails if that rewrite changed a file that was not committed. A hand-edited index, or a report file with no manifest row, does not pass.

On a push to `main` it does that again, then deploys to GitHub Pages, but only when Pages is set to deploy from GitHub Actions. If it is not, the workflow says so and stops, and the checks still pass. Run the workflow again after turning Pages on.

The published site is the directory, the manifest, the styles, the fonts, and the report files. The script and this README are not part of the site. There is no analytics and no secret.

## Turning on Pages

This has to be done once, by someone with admin on the repository.

Settings → Pages → Build and deployment → Source: **GitHub Actions**.

There is no branch to pick. Saving that source is the whole change. If the workflow has already run on `main` before you do this, open the Actions tab, choose Pages, and run it again.

Do not set a custom domain on this repository.
