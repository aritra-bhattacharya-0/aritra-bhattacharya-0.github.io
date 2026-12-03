# Personal website + CV — one source of truth

This repository builds **both** the website (https://aritra-bhattacharya-0.github.io/)
**and** the CV (`cv.pdf`) from a single data file: `papers.yaml`.

```
papers.yaml  ──▶  pubtool.py  ──▶  index.html  (Publications section)
                              ──▶  cv.tex ──▶  cv.pdf   (Publications + Preprints)
```

## Everyday use

> One-time prerequisite (only the first time): `pip install pyyaml`

### 1. Add a new preprint

```bash
python pubtool.py add https://arxiv.org/abs/2407.14652
```

The title, full author list, and submission date are fetched automatically from
arXiv and added to `papers.yaml` as a preprint. The website and CV are rebuilt
in the same step. Then push:

```bash
git add -A && git commit -m "new preprint" && git push
```

### 2. A paper got accepted — add the journal info

```bash
python pubtool.py publish 2407.14652 \
    --venue "Journal of Great Mathematics" \
    --volume "12 (2027), no. 3" \
    --pub-date 2027-03 \
    --link "https://doi.org/..."
```

The paper is marked as published — on the website it stays in the single
date-ordered list, now with both the journal and the arXiv link; in the CV the
entry gains a journal line (with DOI, auto-looked-up on zbMATH) and a separate
arXiv line. Only `--venue` is required; the rest is optional.

To fetch a DOI for an already-published paper (zbMATH lookup by arXiv id):

```bash
python pubtool.py doi 2311.07904
```

### 3. Don't want to run anything locally?

Edit `papers.yaml` directly — even in GitHub's web editor (click the pencil icon)
— and commit. The GitHub Action (`.github/workflows/build.yml`) rebuilds the
website pages, `cv.tex`, and compiles `cv.pdf` automatically, and commits the
results back. `[skip ci]` in the auto-commit prevents infinite loops.

Other handy commands:

```bash
python pubtool.py list                 # show all papers
python pubtool.py fetch 2407.14652     # show arXiv metadata for an id
python pubtool.py build                # rebuild everything from papers.yaml
```

## First-time setup (one time only)

1. **Replace your repo contents with this folder.** In your local clone of
   `aritra-bhattacharya-0.github.io`:

   ```bash
   # back up the old version first
   git rm -r --cached . && git clean -fdx --dry-run   # preview what goes away
   # copy the contents of this folder into the repo (keep .git!)
   cp -r /path/to/this/folder/. /path/to/your/repo/
   git add -A
   git commit -m "New website + automated publication workflow"
   git push
   ```

   The old files `cv2_aritra_bhattacharya.pdf` and `cv.pdf` will be replaced by
   the generated `cv.pdf`. (`index.html` is overwritten by the new design; the
   old pages remain in git history — delete `talks.html`, `teaching.html` and
   `conferences.html` from your repo with `git rm` when you push.)

2. **Enable the GitHub Action.** It needs write permission: in your repo go to
   **Settings → Actions → General → Workflow permissions** and choose
   **"Read and write permissions"**. (First push of `.github/workflows/build.yml`
   activates it; it runs on every push that touches `papers.yaml`, `pubtool.py`,
   or `templates/`.)

3. **Local Python (optional).** Python 3.9+ and `pip install pyyaml`. To compile
   `cv.pdf` locally you also need a LaTeX compiler — either
   [tectonic](https://tectonic.typesetting.org/) (single binary, recommended) or
   any TeX Live with `pdflatex`. Without a compiler, `pubtool.py build` still
   updates all HTML and `cv.tex`, and the GitHub Action compiles the PDF.

## Customising

| What | Where |
|---|---|
| Publications, coauthors, venues, journal links, DOIs | `papers.yaml` (via `pubtool.py` or by hand) |
| About / Research text, contact line | `templates/index.html` (single-page site) |
| Colours, fonts, spacing | `static/style.css` (CSS variables at the top) |
| CV wording (education, talks, posters…) | `templates/cv.tex` — everything except the publication lists is plain LaTeX |
| Personal info (email, phone, nationality, date of birth) | `templates/cv.tex`, "Personal Information" section at the end |

After editing any template, run `python pubtool.py build` (or just push — the
Action rebuilds too).

## How it works

- `pubtool.py` reads `papers.yaml` and injects the generated list into
  `templates/index.html` and `templates/cv.tex`. The website shows ONE list
  ordered by arXiv submission date, newest first.
- On the website your name is dropped from the "with ..." line; on the CV the
  full author list is shown with your name in coloured small caps
  (`\cvownname` in `templates/cv.tex` — change it to underline, bold, ...).
- Published papers show both links on the web (journal page + arXiv). In the
  CV each published entry has three lines: title + authors / journal + DOI /
  arXiv, all hyperlinked.
- DOIs are stored in `papers.yaml` and looked up automatically from zbMATH
  (`pubtool.py doi <id>`, or during `publish` when `--doi` is not given).
- Short math in titles (e.g. `$q$`, `$P$`) is rendered as italics on the web
  and kept as math in LaTeX.
