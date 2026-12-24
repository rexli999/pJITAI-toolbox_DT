#!/usr/bin/env python3
"""Convert the decision-tree CSVs into the data used by the decision tree UI.

Every page's tree is validated first. The script exits with status 1 if any
page has errors, so a typo in a CSV never reaches the UI.

Each page has its own CSV in trees/, named after the page key that its template
passes as dt_page (e.g. trees/intercept.csv). A header-only CSV means "no tree yet".

Usage, from the repo root. With no arguments it reads trees/ and writes both the
app's data file and the shareable single-file prototype:
    python3 experimental_features/decision_trees/csv_to_trees.py

Or name the sources and outputs yourself. A source may be a folder of per-page
CSVs, or one CSV with a 'page' column (the older format, still used by v0):
    python3 csv_to_trees.py decision_trees.csv --js trees.js \\
        --single-file decision_tree_prototype.html --template index.html

The data file is what the Toolbox app loads (apps/templates/includes/decision_tree.html).
"""
import argparse
import csv
import json
import os
import re
import sys
from collections import OrderedDict

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
TREES_DIR = os.path.join(HERE, "trees")
DEFAULT_JS = os.path.join(REPO, "apps", "static", "assets", "js", "decision_trees_data.js")
PROTOTYPE_DIR = os.path.join(HERE, "prototype", "decision_tree_v1")
DEFAULT_TEMPLATE = os.path.join(PROTOTYPE_DIR, "index.html")
DEFAULT_SINGLE_FILE = os.path.join(PROTOTYPE_DIR, "decision_tree_prototype.html")
# 'page' is needed only in a CSV that holds several pages; 'order' and 'tone' are optional
REQUIRED_COLUMNS = ["id", "kind", "from", "to", "label", "detail"]
NODE_KINDS = ("decision", "instruction")
EDGE_KIND = "edge"
EDGE_TONES = ("green", "orange")   # optional 'tone' column: tints an option and its arrow label
NODE_TONES = ("optional",)   # 'tone' on a box: 'optional' draws it with a dashed outline
ALLOWED_TAGS = {"a", "b", "strong", "i", "em", "sub", "sup", "ul", "ol", "li", "br", "p", "code"}
MAX_NODE_LABEL = 60
MAX_EDGE_LABEL = 40
TAG_RE = re.compile(r"</?\s*([a-zA-Z][a-zA-Z0-9]*)")
# Script names that --single-file replaces with freshly generated data (v0 uses trees.js)
DATA_FILES = ("trees.js", "decision_trees_data.js")
SCRIPT_RE = re.compile(r'<script src="([^"]+)"></script>')
LINK_RE = re.compile(r'<link rel="stylesheet" href="([^"]+)">')
BULLET_RE = re.compile(r"^\s*[-*]\s+(.*)")
NUMBERED_RE = re.compile(r"^\s*\d+[.)]\s+(.*)")
INLINE_MARKDOWN = [
    (re.compile(r"`([^`]+)`"), r"<code>\1</code>"),
    (re.compile(r"\*\*(.+?)\*\*"), r"<b>\1</b>"),
    (re.compile(r"(?<![*\w])\*(?!\s)(.+?)(?<!\s)\*(?!\w)"), r"<i>\1</i>"),
    (re.compile(r"\[([^\]]+)\]\(([^)\s]+)\)"), r'<a href="\2">\1</a>'),
    (re.compile(r"~([^~\s]+)~"), r"<sub>\1</sub>"),     # α~0~ -> α<sub>0</sub>
    (re.compile(r"\^([^^\s]+)\^"), r"<sup>\1</sup>"),   # σ^2^ -> σ<sup>2</sup>
]


def markdown_to_html(text):
    """Convert the Markdown subset allowed in 'detail' cells to HTML.

    Blank line = new paragraph, line break = <br>, "- " / "* " bullets,
    "1. " numbered lists, **bold**, *italic*, `code`, [text](url),
    α~0~ subscript and σ^2^ superscript. HTML passes through unchanged, and a
    single paragraph is not wrapped in <p>, so HTML-only cells come out as-is.
    """
    segments = []  # (is_text, html) per paragraph or list

    def inline(s):
        for pattern, repl in INLINE_MARKDOWN:
            s = pattern.sub(repl, s)
        return s

    for para in re.split(r"\n[ \t]*\n", text.strip()):
        lines, items, list_tag = [], [], None
        for line in para.split("\n") + [None]:
            m_bullet = line is not None and BULLET_RE.match(line)
            m = m_bullet or (line is not None and NUMBERED_RE.match(line))
            tag = "ul" if m_bullet else "ol"
            # Close the open list or paragraph when the block type changes
            if items and (not m or tag != list_tag):
                segments.append((False, "<%s>%s</%s>" % (
                    list_tag, "".join("<li>%s</li>" % i for i in items), list_tag)))
                items = []
            if lines and m or line is None and lines:
                segments.append((True, "<br>".join(lines)))
                lines = []
            if m:
                list_tag = tag
                items.append(inline(m.group(1).strip()))
            elif line is not None and line.strip():
                lines.append(inline(line.strip()))

    if len(segments) == 1 and segments[0][0]:
        return segments[0][1]
    return "".join("<p>%s</p>" % html if is_text else html for is_text, html in segments)


def load_rows(csv_path, page=None):
    """Read one CSV. Returns (rows, errors).

    page: the page key for every row (a per-page CSV). If it is None, each row
    takes its page from the 'page' column.
    """
    name = os.path.basename(csv_path)
    errors = []
    # utf-8-sig strips the byte-order mark that Excel adds to "CSV UTF-8" exports
    with open(csv_path, newline="", encoding="utf-8-sig") as f:
        reader = csv.DictReader(f)
        columns = [c.strip() for c in (reader.fieldnames or [])]
        missing = [c for c in REQUIRED_COLUMNS if c not in columns]
        if page is None and "page" not in columns:
            missing.insert(0, "page")
        if missing:
            return [], ["%s: missing column(s): %s" % (name, ", ".join(missing))]
        rows = []
        # Row numbers match the spreadsheet (header is row 1)
        for row_no, row in enumerate(reader, start=2):
            clean = {k.strip(): (v or "").strip() for k, v in row.items() if k}
            if not any(clean.values()):
                continue
            clean["_where"] = "%s row %d" % (name, row_no)
            if page is not None:
                if clean.get("page") and clean["page"] != page:
                    errors.append("%s: 'page' is %r, but this file is for %r (leave 'page' blank)"
                                  % (clean["_where"], clean["page"], page))
                clean["page"] = page
            rows.append(clean)
    return rows, errors


def load_sources(paths):
    """Read CSV files and folders of per-page CSVs. Returns (rows, errors, empty_pages)."""
    rows, errors, empty = [], [], []
    for path in paths:
        if os.path.isdir(path):
            files = sorted(f for f in os.listdir(path) if f.lower().endswith(".csv"))
            if not files:
                errors.append("%s: no .csv files" % path)
            for f in files:
                page = os.path.splitext(f)[0]
                file_rows, file_errors = load_rows(os.path.join(path, f), page)
                rows += file_rows
                errors += file_errors
                if not file_rows and not file_errors:
                    empty.append(page)
        else:
            file_rows, file_errors = load_rows(path)
            rows += file_rows
            errors += file_errors
    return rows, errors, empty


def build_trees(rows):
    """Group rows by page and validate each tree. Returns (trees, errors, warnings)."""
    pages = OrderedDict()
    errors = []
    for row in rows:
        where = row["_where"]
        if not row["page"]:
            errors.append("%s: missing 'page'" % where)
            continue
        tree = pages.setdefault(row["page"], {"nodes": [], "edges": []})
        kind = row["kind"].lower()
        if kind in NODE_KINDS:
            node = {"id": row["id"], "kind": kind, "label": row["label"],
                    "detail": markdown_to_html(row["detail"]), "_where": where}
            tone = row.get("tone", "").lower()
            if tone in NODE_TONES:
                node["tone"] = tone
            elif tone:
                errors.append("%s: 'tone' on a box must be %s or empty (got %r)"
                              % (where, " or ".join(NODE_TONES), row["tone"]))
            tree["nodes"].append(node)
        elif kind == EDGE_KIND:
            order = None
            if row.get("order"):
                try:
                    order = int(row["order"])
                except ValueError:
                    errors.append("%s: 'order' must be a whole number" % where)
            edge = {"id": row["id"] or "%s__%s" % (row["from"], row["to"]),
                    "from": row["from"], "to": row["to"], "label": row["label"],
                    "detail": markdown_to_html(row["detail"]), "order": order, "_where": where}
            tone = row.get("tone", "").lower()
            if tone in EDGE_TONES:
                edge["tone"] = tone
            elif tone:
                errors.append("%s: 'tone' must be %s or empty (got %r)"
                              % (where, " or ".join(EDGE_TONES), row["tone"]))
            tree["edges"].append(edge)
        else:
            errors.append("%s: kind must be decision, instruction or edge (got %r)"
                          % (where, row["kind"]))

    warnings = []
    for page, tree in pages.items():
        page_errors, page_warnings = validate_tree(tree)
        errors += ["[%s] %s" % (page, m) for m in page_errors]
        warnings += ["[%s] %s" % (page, m) for m in page_warnings]
        # Stable sort: edges with an 'order' come first, in that order; the rest keep CSV order
        tree["edges"].sort(key=lambda e: (e["order"] is None, e["order"] or 0))
        for item in tree["nodes"] + tree["edges"]:
            item.pop("_where", None)
    return pages, errors, warnings


def validate_tree(tree):
    errors, warnings = [], []
    nodes = OrderedDict()
    for n in tree["nodes"]:
        if not n["id"]:
            errors.append("%s: node is missing 'id'" % n["_where"])
        elif n["id"] in nodes:
            errors.append("%s: duplicate node id %r" % (n["_where"], n["id"]))
        else:
            nodes[n["id"]] = n
        if not n["label"]:
            errors.append("%s: node %r is missing 'label'" % (n["_where"], n["id"]))
        elif len(n["label"]) > MAX_NODE_LABEL:
            warnings.append("%s: node label is %d characters (aim for <= %d)"
                            % (n["_where"], len(n["label"]), MAX_NODE_LABEL))

    children = {nid: [] for nid in nodes}
    labelled = {nid: set() for nid in nodes}   # node id -> {whether each outgoing edge has a label}
    has_parent = set()
    edge_ids = set()
    for e in tree["edges"]:
        if e["id"] in edge_ids:
            errors.append("%s: duplicate edge %r" % (e["_where"], e["id"]))
        edge_ids.add(e["id"])
        missing_end = False
        for end in ("from", "to"):
            if e[end] not in nodes:
                errors.append("%s: edge '%s' value %r is not a node on this page"
                              % (e["_where"], end, e[end]))
                missing_end = True
        if missing_end:
            continue
        if e["from"] == e["to"]:
            errors.append("%s: edge points from %r to itself" % (e["_where"], e["from"]))
            continue
        children[e["from"]].append(e["to"])
        labelled[e["from"]].add(bool(e["label"]))
        has_parent.add(e["to"])
        if nodes[e["from"]]["kind"] == "decision" and not e["label"]:
            errors.append("%s: edges leaving a decision need a 'label'" % e["_where"])
        if len(e["label"]) > MAX_EDGE_LABEL:
            warnings.append("%s: edge label is %d characters (aim for <= %d)"
                            % (e["_where"], len(e["label"]), MAX_EDGE_LABEL))

    for item in tree["nodes"] + tree["edges"]:
        bad = sorted({t.lower() for t in TAG_RE.findall(item["detail"])} - ALLOWED_TAGS)
        if bad:
            errors.append("%s: 'detail' uses HTML tag(s) not allowed: %s"
                          % (item["_where"], ", ".join(bad)))

    # A step (instruction) may have several outgoing edges: all unlabelled means
    # "do each of these", all labelled means "cases: follow the one that applies".
    # A mix would be ambiguous, so it is an error.
    for nid, n in nodes.items():
        out = len(children[nid])
        if n["kind"] == "decision" and out < 2:
            errors.append("%s: decision %r needs at least 2 outgoing edges (has %d)"
                          % (n["_where"], nid, out))
        if n["kind"] == "instruction" and len(labelled[nid]) > 1:
            errors.append("%s: instruction %r has some labelled and some unlabelled outgoing "
                          "edges; label all of them (cases) or none (do each)" % (n["_where"], nid))

    roots = [nid for nid in nodes if nid not in has_parent]
    if len(roots) != 1:
        errors.append("expected exactly one root (a node with no incoming edge), found %d: %s"
                      % (len(roots), ", ".join(roots) or "none"))
        return errors, warnings

    # Depth-first search from the root: finds cycles and unreachable nodes
    state = {}  # node id -> "visiting" | "done"

    def visit(nid):
        state[nid] = "visiting"
        for child in children[nid]:
            if state.get(child) == "visiting":
                errors.append("cycle: %r leads back to %r" % (nid, child))
            elif child not in state:
                visit(child)
        state[nid] = "done"

    visit(roots[0])
    unreachable = [nid for nid in nodes if nid not in state]
    if unreachable:
        errors.append("not reachable from root %r: %s" % (roots[0], ", ".join(unreachable)))
    return errors, warnings


def to_js(trees):
    # Escaping "</" keeps the data safe to inline inside a <script> tag
    data = json.dumps(trees, ensure_ascii=False, indent=2).replace("</", "<\\/")
    return ("// Generated by experimental_features/decision_trees/csv_to_trees.py. Edit the CSV, not this file.\n"
            "window.TREES = %s;\n" % data)


def build_single_file(template_path, trees_js):
    """Inline local scripts and stylesheets so the page works as one shareable file."""
    base = os.path.dirname(os.path.abspath(template_path))

    def read(rel):
        with open(os.path.join(base, rel), encoding="utf-8") as f:
            return f.read()

    def inline_script(m):
        src = m.group(1)
        code = trees_js if os.path.basename(src) in DATA_FILES else read(src)
        return "<script>\n%s\n</script>" % code.replace("</script", "<\\/script")

    def inline_style(m):
        return "<style>\n%s\n</style>" % read(m.group(1))

    with open(template_path, encoding="utf-8") as f:
        html = f.read()
    html = SCRIPT_RE.sub(inline_script, html)
    return LINK_RE.sub(inline_style, html)


def write(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)
    print("wrote %s" % path)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("sources", nargs="*",
                        help="CSV files or folders of per-page CSVs (default: trees/, and the "
                             "standard --js, --single-file and --template paths)")
    parser.add_argument("--js", help="write window.TREES = {...} to this .js file")
    parser.add_argument("--json", help="write the trees as JSON to this file")
    parser.add_argument("--single-file", help="write a self-contained HTML page to this file")
    parser.add_argument("--template", help="HTML page to inline for --single-file")
    args = parser.parse_args()
    if not args.sources:
        args.sources = [TREES_DIR]
        args.js = args.js or DEFAULT_JS
        if not args.single_file:
            args.single_file, args.template = DEFAULT_SINGLE_FILE, DEFAULT_TEMPLATE
    if args.single_file and not args.template:
        parser.error("--single-file needs --template")

    rows, errors, empty = load_sources(args.sources)
    trees, tree_errors, warnings = build_trees(rows)
    errors += tree_errors
    for w in warnings:
        print("warning: %s" % w)
    if errors:
        for e in errors:
            print("error: %s" % e)
        sys.exit(1)
    for page, tree in trees.items():
        print("%s: %d nodes, %d edges" % (page, len(tree["nodes"]), len(tree["edges"])))
    for page in empty:
        print("%s: no tree yet" % page)

    trees_js = to_js(trees)
    if args.js:
        write(args.js, trees_js)
    if args.json:
        write(args.json, json.dumps(trees, ensure_ascii=False, indent=2) + "\n")
    if args.single_file:
        write(args.single_file, build_single_file(args.template, trees_js))


if __name__ == "__main__":
    main()
