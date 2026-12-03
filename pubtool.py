#!/usr/bin/env python3
"""
pubtool.py — one source of truth (papers.yaml) for the website AND the CV.

Usage
-----
  python pubtool.py add https://arxiv.org/abs/2407.14652
      Fetch title / full author list / submission date from arXiv and add
      the paper to papers.yaml as a preprint.

  python pubtool.py publish 2407.14652 --venue "Journal Name" \
          --volume "12 (2027), no. 3" --pub-date 2027-03 \
          --link "https://doi.org/..."
      Mark a paper as published (venue/volume/link show up on the website
      and in the CV).  All flags except --venue are optional.

  python pubtool.py build
      Regenerate index.html (publications), copy the other pages,
      regenerate cv.tex and compile cv.pdf (if tectonic/pdflatex is found).

  python pubtool.py list
      Show the papers currently in papers.yaml.

  python pubtool.py fetch 2407.14652
      Print the arXiv metadata for an id without changing anything.

Only dependency: PyYAML (pip install pyyaml).
"""

import argparse
import html
import re
import shutil
import subprocess
import sys
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date
from pathlib import Path

import json

try:
    import yaml
except ImportError:
    sys.stderr.write(
        "PyYAML is required. Install it with:   pip install pyyaml\n")
    raise SystemExit(1)

ROOT = Path(__file__).resolve().parent
DATA_FILE = ROOT / "papers.yaml"
TEMPLATE_INDEX = ROOT / "template-index.html"
TEMPLATE_CV = ROOT / "template-cv.tex"

ARXIV_ABS = "https://arxiv.org/abs/"
ARXIV_API = "https://export.arxiv.org/api/query?id_list="
ZBMATH_API = "https://api.zbmath.org/v1/document/_search"


# --------------------------------------------------------------------------
# data file
# --------------------------------------------------------------------------


def yq(s):
    """Quote a string as a valid YAML double-quoted scalar."""
    return json.dumps(str(s), ensure_ascii=False)

def load_data():
    with open(DATA_FILE, encoding="utf-8") as f:
        return yaml.safe_load(f)


def save_data(data):
    """Write papers.yaml back, keeping the published block before preprints."""
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        f.write(yaml_header())
        f.write("own_name: %s\n\n" % yq(data["own_name"]))
        f.write("papers:\n")
        for paper in sort_papers(data["papers"]):
            f.write(paper_entry(paper))
            f.write("\n")


def yaml_header():
    return """\
# ============================================================================
#  PUBLICATIONS — single source of truth for the website AND the CV
#
#  You almost never need to edit this file by hand:
#
#    Add a new preprint (title/authors/date are fetched from arXiv for you):
#        python pubtool.py add https://arxiv.org/abs/2407.14652
#
#    Mark a paper as published:
#        python pubtool.py publish 2407.14652 \\
#            --venue "Journal Name" --volume "12 (2027) 345-367" \\
#            --pub-date 2027-03 --link "https://doi.org/..."
#
#  You can also edit this file directly on github.com (the GitHub Action
#  rebuilds the website and CV automatically on every push).
#
#  Fields: id, title, authors (full list, own name exactly as in own_name),
#  date (arXiv date, used for sorting), status (published/preprint),
#  venue, volume, pub_date (YYYY or YYYY-MM, ordering), link, note.
# ============================================================================
"""


def paper_entry(p):
    lines = ['  - id: "%s"' % p["id"]]
    lines.append("    title: %s" % yq(p["title"]))
    authors = ", ".join(yq(a) for a in p.get("authors", []))
    lines.append("    authors: [%s]" % authors)
    lines.append('    date: "%s"' % p.get("date", ""))
    lines.append("    status: %s" % p.get("status", "preprint"))
    if p.get("status") == "published":
        if p.get("venue"):
            lines.append("    venue: %s" % yq(p["venue"]))
        if p.get("volume"):
            lines.append("    volume: %s" % yq(p["volume"]))
        if p.get("pub_date"):
            lines.append('    pub_date: "%s"' % p["pub_date"])
        if p.get("link"):
            lines.append('    link: "%s"' % p["link"])
        if p.get("doi"):
            lines.append('    doi: "%s"' % p["doi"])
    if p.get("note"):
        lines.append("    note: %s" % yq(p["note"]))
    return "\n".join(lines) + "\n"


# --------------------------------------------------------------------------
# arXiv fetching
# --------------------------------------------------------------------------

def normalize_arxiv_id(raw):
    """Accept an arXiv URL or bare id, return '2407.14652' (version stripped)."""
    m = re.search(r"(\d{4}\.\d{4,5})(v\d+)?", raw)
    if not m:
        raise SystemExit("Could not find an arXiv id in: %r" % raw)
    return m.group(1)


def fetch_arxiv(arxiv_id):
    """Return {id, title, authors, date} from the arXiv API."""
    url = ARXIV_API + arxiv_id
    req = urllib.request.Request(url, headers={"User-Agent": "pubtool/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        xml = resp.read()
    ns = {"a": "http://www.w3.org/2005/Atom"}
    entries = ET.fromstring(xml).findall("a:entry", ns)
    if not entries:
        raise SystemExit("arXiv returned no entry for %s" % arxiv_id)
    e = entries[0]
    return {
        "id": arxiv_id,
        "title": " ".join(e.find("a:title", ns).text.split()),
        "authors": [a.find("a:name", ns).text for a in e.findall("a:author", ns)],
        "date": e.find("a:published", ns).text[:10],
    }


def fetch_doi(arxiv_id):
    """Best-effort DOI lookup on zbMATH. Returns a doi string or None."""
    from urllib.parse import urlencode
    qs = urlencode({"search_string": "arXiv:" + arxiv_id,
                    "results_per_page": 1})
    req = urllib.request.Request(ZBMATH_API + "?" + qs,
                                 headers={"User-Agent": "pubtool/1.0"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            data = json.loads(resp.read())
    except Exception:
        return None
    for r in data.get("result") or []:
        for l in r.get("links", []):
            if l.get("type") == "doi" and l.get("identifier"):
                return l["identifier"]
    return None


# --------------------------------------------------------------------------
# sorting
# --------------------------------------------------------------------------

def sort_key(p):
    if p.get("status") == "published":
        pd = str(p.get("pub_date") or p.get("date") or "")
        year = pd[:4] if len(pd) >= 4 else "0000"
        month = pd[5:7] if len(pd) >= 7 else "00"
        return (1, year, month, str(p.get("date", "")))
    return (0, str(p.get("date", ""))[:4], str(p.get("date", ""))[5:7],
            str(p.get("date", "")))


def sort_papers(papers):
    """Published first (by pub_date desc), then preprints (by arXiv date desc).
    Used for the order of entries inside papers.yaml."""
    published = sorted((p for p in papers if p.get("status") == "published"),
                       key=sort_key, reverse=True)
    preprints = sorted((p for p in papers if p.get("status") != "published"),
                       key=sort_key, reverse=True)
    return published + preprints


def sort_combined(papers):
    """One list, newest first, ordered by arXiv submission date."""
    return sorted(papers, key=lambda p: str(p.get("date", "")), reverse=True)


# --------------------------------------------------------------------------
# name helpers
# --------------------------------------------------------------------------

def coauthors(p, own_name):
    return [a for a in p.get("authors", []) if a.strip() != own_name]


def joined(names):
    """['A','B','C'] -> 'A, B and C'  (British 'and', matching the site style)."""
    if not names:
        return ""
    if len(names) == 1:
        return names[0]
    if len(names) == 2:
        return "%s and %s" % (names[0], names[1])
    return ", ".join(names[:-1]) + " and " + names[-1]


def tex2html(title):
    """Escape HTML, and render short $...$ math (like $q$) as italics."""
    t = html.escape(title, quote=False)

    def repl(m):
        return "<i>%s</i>" % m.group(1)

    return re.sub(r"\$([^$]+)\$", repl, t)


def tex_escape(s):
    """Escape LaTeX special chars, but keep $...$ math segments intact."""
    parts = re.split(r"(\$[^$]+\$)", s)
    out = []
    for part in parts:
        if part.startswith("$") and part.endswith("$"):
            out.append(part)
        else:
            part = part.replace("\\", r"\textbackslash{}")
            for ch in ("&", "%", "#", "_"):
                part = part.replace(ch, "\\" + ch)
            out.append(part)
    return "".join(out)


# --------------------------------------------------------------------------
# website generation
# --------------------------------------------------------------------------

def pub_html(p):
    aid = p["id"]
    title_html = tex2html(p["title"])
    is_published = p.get("status") == "published"
    main_link = p.get("link") if (is_published and p.get("link")) else ARXIV_ABS + aid
    parts = ['    <li>',
             '      <div class="pub-title"><a href="%s">%s</a>'
             ' <span class="arx"><a href="%s%s">arXiv:%s</a></span></div>'
             % (main_link, title_html, ARXIV_ABS, aid, aid)]
    co = coauthors(p, OWN_NAME)
    if co:
        parts.append('      <div class="pub-authors">with %s</div>' % html.escape(joined(co)))
    if is_published and p.get("venue"):
        venue = '<span class="venue-name">%s</span>' % html.escape(p["venue"])
        if p.get("volume"):
            venue += ", " + html.escape(str(p["volume"]))
        if p.get("link"):
            venue = '<a href="%s">%s</a>' % (p["link"], venue)
        parts.append('      <div class="pub-venue">%s</div>' % venue)
    if p.get("note"):
        parts.append('      <div class="pub-venue"><span class="pub-note">%s</span></div>'
                     % html.escape(p["note"]))
    parts.append('    </li>')
    return "\n".join(parts)


def publications_html(papers):
    """One combined list, newest first."""
    items = "\n".join(pub_html(p) for p in sort_combined(papers))
    return '    <ol class="pub-list">\n%s\n    </ol>' % items


def build_site(data):
    papers = data["papers"]
    template = TEMPLATE_INDEX.read_text(encoding="utf-8")
    out = template.replace("{{PUBLICATIONS}}", publications_html(papers))
    (ROOT / "index.html").write_text(out, encoding="utf-8")
    print("  wrote index.html")


# --------------------------------------------------------------------------
# CV generation (LaTeX)
# --------------------------------------------------------------------------

def tex_authors(p):
    return ", ".join(r"\cvownname{%s}" % tex_escape(a) if a.strip() == OWN_NAME
                     else tex_escape(a) for a in p.get("authors", []))


def tex_pub_entry(p, number):
    aid = p["id"]
    lines = ["  \\item \\textbf{%s}, %s,\\\\" % (tex_escape(p["title"]), tex_authors(p))]
    if p.get("status") == "published" and p.get("venue"):
        venue = r"\emph{%s}" % tex_escape(p["venue"])
        if p.get("volume"):
            venue += " " + tex_escape(str(p["volume"]))
        if p.get("link"):
            venue = r"\href{%s}{%s}" % (p["link"], venue)
        tail = [venue + "."]
        if p.get("doi"):
            tail.append(r"\href{https://doi.org/%s}{doi:%s}." % (p["doi"], p["doi"]))
        if p.get("note"):
            tail.append(tex_escape(p["note"]) + ".")
        lines.append("  " + " ".join(tail) + r"\\")
    lines.append("  " + r"\href{%s%s}{arXiv:%s}." % (ARXIV_ABS, aid, aid))
    return "\n".join(lines)


def cv_publications_tex(papers):
    published = [p for p in sort_papers(papers) if p.get("status") == "published"]
    preprints = [p for p in sort_papers(papers) if p.get("status") != "published"]
    blocks = []
    if published:
        items = "\n\n".join(tex_pub_entry(p, i + 1)
                            for i, p in enumerate(published))
        blocks.append("\\cvsection{Publications}\n"
                      "\\begin{cvpublist}\n%s\n\\end{cvpublist}" % items)
    if preprints:
        items = "\n\n".join(tex_pub_entry(p, i + 1)
                            for i, p in enumerate(preprints))
        blocks.append("\\cvsection{Preprints}\n"
                      "\\begin{cvpublist}\n%s\n\\end{cvpublist}" % items)
    return "\n\n".join(blocks)


def build_cv_tex(data):
    template = TEMPLATE_CV.read_text(encoding="utf-8")
    out = template.replace("%%PUBLICATIONS%%", cv_publications_tex(data["papers"]))
    (ROOT / "cv.tex").write_text(out, encoding="utf-8")
    print("  wrote cv.tex")


def compile_pdf():
    """Compile cv.pdf with tectonic or pdflatex, whichever is available."""
    if shutil.which("tectonic"):
        cmd = ["tectonic", "--keep-logs", "cv.tex"]
    elif shutil.which("pdflatex"):
        cmd = ["pdflatex", "-interaction=nonstopmode", "cv.tex"]
    else:
        print("  ! no LaTeX compiler found (tectonic/pdflatex); skipped cv.pdf")
        return False
    for _ in range(2):  # two passes for cross-references / hyperref
        r = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True)
        if r.returncode != 0:
            print(r.stdout[-3000:])
            print(r.stderr[-2000:])
            raise SystemExit("LaTeX compilation failed")
    print("  wrote cv.pdf")
    return True


# --------------------------------------------------------------------------
# sitemap
# --------------------------------------------------------------------------

def build_sitemap():
    today = date.today().isoformat()
    pages = ["index.html"]
    urls = "\n".join(
        "  <url><loc>https://aritra-bhattacharya-0.github.io/%s</loc>"
        "<lastmod>%s</lastmod></url>" % (p, today) for p in pages)
    (ROOT / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n%s\n'
        "</urlset>\n" % urls, encoding="utf-8")
    print("  wrote sitemap.xml")


# --------------------------------------------------------------------------
# commands
# --------------------------------------------------------------------------

OWN_NAME = "Aritra Bhattacharya"


def cmd_add(args):
    data = load_data()
    aid = normalize_arxiv_id(args.link)
    if any(p["id"] == aid for p in data["papers"]):
        raise SystemExit("%s is already in papers.yaml" % aid)
    print("Fetching %s from arXiv ..." % aid)
    meta = fetch_arxiv(aid)
    data["papers"].append({
        "id": aid, "title": meta["title"], "authors": meta["authors"],
        "date": meta["date"], "status": "preprint",
    })
    save_data(data)
    print("Added: %s" % meta["title"])
    if meta["authors"] and OWN_NAME not in [a.strip() for a in meta["authors"]]:
        print("  ! warning: own name (%r) not in the arXiv author list"
              % OWN_NAME)
    cmd_build(args)


def cmd_publish(args):
    data = load_data()
    aid = normalize_arxiv_id(args.id)
    for p in data["papers"]:
        if p["id"] == aid:
            break
    else:
        raise SystemExit("%s not found in papers.yaml — add it first" % aid)
    p["status"] = "published"
    if args.venue:
        p["venue"] = args.venue
    if args.volume:
        p["volume"] = args.volume
    if args.pub_date:
        p["pub_date"] = args.pub_date
    if args.link:
        p["link"] = args.link
    if args.note:
        p["note"] = args.note
    if args.doi:
        p["doi"] = args.doi
    elif not p.get("doi") and not getattr(args, "no_fetch_doi", False):
        print("Looking up DOI on zbMATH ...")
        doi = fetch_doi(aid)
        if doi:
            p["doi"] = doi
            print("  found: %s" % doi)
        else:
            print("  ! none found (add later with: pubtool.py doi %s)" % aid)
    save_data(data)
    print("Marked as published: %s" % p["title"])
    cmd_build(args)


def cmd_doi(args):
    data = load_data()
    aid = normalize_arxiv_id(args.id)
    doi = fetch_doi(aid)
    if not doi:
        raise SystemExit("no DOI found on zbMATH for %s" % aid)
    for p in data["papers"]:
        if p["id"] == aid:
            p["doi"] = doi
            save_data(data)
            print("%s -> doi:%s" % (aid, doi))
            cmd_build(args)
            return
    raise SystemExit("%s not found in papers.yaml" % aid)


def cmd_list(_args):
    data = load_data()
    for p in sort_papers(data["papers"]):
        badge = "PUB " if p.get("status") == "published" else "pre "
        venue = ("  -> " + p["venue"]) if p.get("venue") else ""
        print("%s %s  %s%s" % (badge, p["id"], p["title"][:70], venue))


def cmd_fetch(args):
    meta = fetch_arxiv(normalize_arxiv_id(args.id))
    print("id:      %s" % meta["id"])
    print("title:   %s" % meta["title"])
    print("authors: %s" % ", ".join(meta["authors"]))
    print("date:    %s" % meta["date"])


def cmd_build(args):
    data = load_data()
    global OWN_NAME
    OWN_NAME = str(data.get("own_name", OWN_NAME))
    print("Building ...")
    build_site(data)
    build_cv_tex(data)
    build_sitemap()
    if getattr(args, "no_pdf", False):
        print("  skipped cv.pdf (--no-pdf)")
    else:
        compile_pdf()
    print("Done. Review and then:  git add -A && git commit -m 'update' && git push")


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("add", help="add a preprint from an arXiv link")
    p.add_argument("link", help="arXiv URL or bare id, e.g. 2407.14652")
    p.add_argument("--no-pdf", action="store_true", help="skip compiling cv.pdf")
    p.set_defaults(func=cmd_add)

    p = sub.add_parser("publish", help="mark a paper as published")
    p.add_argument("id", help="arXiv id")
    p.add_argument("--venue", help="journal / proceedings name")
    p.add_argument("--volume", help="volume, issue, pages, article no.")
    p.add_argument("--pub-date", help="publication date, YYYY or YYYY-MM")
    p.add_argument("--link", help="journal / proceedings URL")
    p.add_argument("--doi", help="DOI (if omitted, looked up on zbMATH)")
    p.add_argument("--no-fetch-doi", action="store_true",
                   help="do not try to look up the DOI on zbMATH")
    p.add_argument("--note", help="extra note, e.g. conference")
    p.add_argument("--no-pdf", action="store_true", help="skip compiling cv.pdf")
    p.set_defaults(func=cmd_publish)

    p = sub.add_parser("doi", help="fetch the DOI from zbMATH and store it")
    p.add_argument("id", help="arXiv id")
    p.add_argument("--no-pdf", action="store_true", help="skip compiling cv.pdf")
    p.set_defaults(func=cmd_doi)

    p = sub.add_parser("list", help="list papers in papers.yaml")
    p.set_defaults(func=cmd_list)

    p = sub.add_parser("fetch", help="show arXiv metadata for an id")
    p.add_argument("id")
    p.set_defaults(func=cmd_fetch)

    p = sub.add_parser("build", help="rebuild website + CV from papers.yaml")
    p.add_argument("--no-pdf", action="store_true", help="skip compiling cv.pdf")
    p.set_defaults(func=cmd_build)

    args = ap.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
