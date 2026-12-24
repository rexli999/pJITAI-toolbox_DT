"""Checks for the decision trees on the Model Settings pages.

The tree content lives in experimental_features/decision_trees/trees/<page>.csv.
csv_to_trees.py validates it and writes apps/static/assets/js/decision_trees_data.js,
which the app loads.
"""
import importlib.util
import os
import re

import pytest

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(REPO, "experimental_features", "decision_trees", "csv_to_trees.py")
TEMPLATES = os.path.join(REPO, "apps", "templates")
REGENERATE = "python3 experimental_features/decision_trees/csv_to_trees.py"

spec = importlib.util.spec_from_file_location("csv_to_trees", SCRIPT)
dt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(dt)

HEADER = "id,kind,from,to,label,detail,order,tone\n"
GOOD_ROWS = (
    "start,decision,,,Start?,,,\n"
    "yes,instruction,,,Do this,,,\n"
    "no,instruction,,,Do that,,,\n"
    ",edge,start,yes,Yes,,1,\n"
    ",edge,start,no,No,,2,\n"
)


def load(paths):
    rows, errors, empty = dt.load_sources(paths)
    trees, tree_errors, _ = dt.build_trees(rows)
    return trees, errors + tree_errors, empty


def template_pages():
    """Page keys that templates pass to includes/decision_tree.html."""
    pages = {}
    for folder, _, files in os.walk(TEMPLATES):
        for f in files:
            if f.endswith(".html"):
                path = os.path.join(folder, f)
                with open(path, encoding="utf-8") as fh:
                    for key in re.findall(r'set dt_page = "([^"]+)"', fh.read()):
                        pages[key] = os.path.relpath(path, REPO)
    return pages


# ---- The real content ---------------------------------------------------------

def test_real_trees_are_valid():
    trees, errors, _ = load([dt.TREES_DIR])
    assert not errors, "\n".join(errors)
    assert "intercept" in trees


def test_data_file_is_up_to_date():
    trees, errors, _ = load([dt.TREES_DIR])
    assert not errors
    with open(dt.DEFAULT_JS, encoding="utf-8") as f:
        on_disk = f.read()
    assert on_disk == dt.to_js(trees), \
        "decision_trees_data.js is out of date with the CSVs. Run: " + REGENERATE


def test_every_csv_belongs_to_a_page_and_every_page_has_a_csv():
    csv_pages = {os.path.splitext(f)[0] for f in os.listdir(dt.TREES_DIR) if f.endswith(".csv")}
    pages = template_pages()
    assert csv_pages - set(pages) == set(), "CSV file(s) with no matching dt_page in a template"
    assert set(pages) - csv_pages == set(), "template dt_page(s) with no CSV in trees/"


# ---- The validator catches mistakes -------------------------------------------

def write(tmp_path, name, text):
    folder = tmp_path / "trees"
    folder.mkdir(exist_ok=True)
    (folder / name).write_text(text, encoding="utf-8")
    return str(folder)


def test_good_fixture_passes_and_file_name_is_the_page(tmp_path):
    trees, errors, empty = load([write(tmp_path, "my_page.csv", HEADER + GOOD_ROWS)])
    assert errors == []
    assert list(trees) == ["my_page"]
    assert [e["to"] for e in trees["my_page"]["edges"]] == ["yes", "no"]


def test_header_only_csv_means_no_tree_yet(tmp_path):
    trees, errors, empty = load([write(tmp_path, "later.csv", HEADER)])
    assert (trees, errors, empty) == ({}, [], ["later"])


@pytest.mark.parametrize("rows, expected", [
    (GOOD_ROWS + "orphan,instruction,,,Lost,,,\n", "exactly one root"),
    (GOOD_ROWS + ",edge,start,nowhere,Maybe,,3,\n", "is not a node on this page"),
    (GOOD_ROWS + ",edge,yes,no,,,,\n,edge,no,yes,,,,\n", "cycle"),
    (GOOD_ROWS.replace(",edge,start,no,No,,2,\n", "") + ",edge,no,yes,,,,\n",
     "needs at least 2 outgoing edges"),
    (GOOD_ROWS.replace("Yes,,1", ",,1"), "need a 'label'"),
    (GOOD_ROWS + "yes,instruction,,,Again,,,\n", "duplicate node id"),
    (GOOD_ROWS.replace("start,decision,,,Start?,,", "start,decision,,,Start?,<script>x</script>,"),
     "HTML tag(s) not allowed"),
    (GOOD_ROWS.replace("yes,instruction", "yes,step"), "kind must be"),
    (GOOD_ROWS.replace("Do this,,,", "Do this,,,maybe"), "'tone' on a box must be"),
    (GOOD_ROWS + "a,instruction,,,A,,,\nb,instruction,,,B,,,\n"
     ",edge,yes,a,If so,,1,\n,edge,yes,b,,,2,\n", "some labelled and some unlabelled"),
])
def test_broken_fixture_fails(tmp_path, rows, expected):
    _, errors, _ = load([write(tmp_path, "broken.csv", HEADER + rows)])
    assert any(expected in e for e in errors), errors


@pytest.mark.parametrize("labels", [("", ""), ("If so", "If not")])
def test_step_may_fan_out(tmp_path, labels):
    """A step's arrows may all be unlabelled (do each) or all labelled (cases)."""
    rows = (GOOD_ROWS + "a,instruction,,,A,,,\nb,instruction,,,B,,,\n"
            ",edge,yes,a,%s,,1,\n,edge,yes,b,%s,,2,\n" % labels)
    trees, errors, _ = load([write(tmp_path, "fan.csv", HEADER + rows)])
    assert errors == []
    assert [e["to"] for e in trees["fan"]["edges"] if e["from"] == "yes"] == ["a", "b"]


def test_optional_tone_on_a_box_is_kept(tmp_path):
    rows = GOOD_ROWS.replace("Do this,,,", "Do this,,,optional")
    trees, errors, _ = load([write(tmp_path, "opt.csv", HEADER + rows)])
    assert errors == []
    tones = {n["id"]: n.get("tone") for n in trees["opt"]["nodes"]}
    assert tones == {"start": None, "yes": "optional", "no": None}


def test_page_column_must_match_file_name(tmp_path):
    text = "page," + HEADER + "".join("other," + line + "\n" for line in GOOD_ROWS.splitlines())
    _, errors, _ = load([write(tmp_path, "mine.csv", text)])
    assert any("this file is for 'mine'" in e for e in errors), errors


def test_missing_column_is_reported(tmp_path):
    _, errors, _ = load([write(tmp_path, "p.csv", "id,kind,from,to,label\n")])
    assert any("missing column(s): detail" in e for e in errors), errors


def test_single_csv_with_page_column_still_works(tmp_path):
    """The older one-file format (used by prototype v0)."""
    path = tmp_path / "all.csv"
    path.write_text("page," + HEADER + "".join("a," + l + "\n" for l in GOOD_ROWS.splitlines()),
                    encoding="utf-8")
    trees, errors, _ = load([str(path)])
    assert errors == [] and list(trees) == ["a"]
