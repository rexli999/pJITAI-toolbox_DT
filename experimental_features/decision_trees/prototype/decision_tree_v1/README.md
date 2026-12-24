# Decision tree prototype v1

> **v1 is the working version.** It started as a copy of `../decision_tree_v0/` (2026-11-02).

A standalone prototype of the interactive Resources decision tree for Model Settings pages. It needs no Flask, MySQL or internet connection.

Since 2026-12-24 the component's code lives **in the app** (`apps/static/assets/`), and this page loads those same files, so a change shows up in both places. The content lives in one CSV per page, in `../../trees/` (`experimental_features/decision_trees/trees/`).

## View it

- **Prototype:** open `index.html` in a browser by double-clicking it. The dropdown at the top lists every page that has a tree.
- **In the Toolbox:** run `./jixin/dev.sh start`, open a project's **Model Settings / Intercept** page, and scroll below Resources and open the last card, "How to set prior values?" (it starts closed, like the other cards). After a JS or CSS change, hard-refresh with Cmd+Shift+R.

## Edit the content

1. Edit the page's CSV in `experimental_features/decision_trees/trees/`, e.g. `intercept.csv`. The file name is the page key, so there is no `page` column; a file with only the header row means "no tree yet". If you use Excel, save it as "CSV UTF-8".
   On an edge row, the optional `tone` column (`green` or `orange`) lightly tints that option card and its arrow label,
   so readers can match the two. On a box row, `tone` = `optional` marks an optional step: the box gets a dashed
   outline and its side panel says "Optional step".
   A decision (hexagon) is a choice: its arrows are options, and each needs a `label`. A step (box) may
   have several arrows too. Leave all of them unlabelled to mean "do each of these" (e.g. set two
   parameters), or label all of them to mean "cases: follow the one that applies". A mix is an error.
   Boxes size to their text, so a line break inside a `label` cell sets where the label wraps.
   Boxes of the same kind under the same decision (its options) all take the widest one's width.
   Format `detail` cells with Markdown: a blank line starts a new paragraph, `- ` starts a bullet,
   `**bold**`, `*italic*`, `[link text](https://…)`, and `α~0~` / `σ^2^` for subscript and superscript.
2. Regenerate the data and the single-file version. Run this from the repo root:
   ```
   python3 experimental_features/decision_trees/csv_to_trees.py
   ```
   This updates the data for both the app and this prototype.
   `tests/test_decision_trees.py` fails if you forget this step.
   The script validates every tree first. If anything is wrong, it prints the CSV row numbers and writes nothing.
3. Reload `index.html`, or hard-refresh the Toolbox page.

## Share it

`decision_tree_prototype.html` contains everything inlined, so you can send just that one file. It opens on any computer. (Zipping this folder alone no longer works, because `index.html` loads files from `apps/static/`.)

## Files

| File | Purpose |
|---|---|
| `apps/static/assets/js/decision_tree.js` | Renderer: `renderDecisionTree()` |
| `apps/static/assets/css/decision_tree.css` | Component styles and `--dt-*` colour variables (light and `body.dark`) |
| `apps/static/assets/plugins/cytoscape/` | Cytoscape.js 3.30.2, dagre 0.8.5, cytoscape-dagre 2.5.0 |
| `apps/templates/includes/decision_tree.html` | The app's partial: `{% set dt_page = "intercept" %}{% set dt_title = "How to set prior values?" %}{% include 'includes/decision_tree.html' %}`; `dt_title` is optional (default "Decision guide"). Every Model Settings page already includes it; the card is hidden while the page's CSV is empty. |
| `experimental_features/decision_trees/trees/<page>.csv` | Tree content (source of truth), one file per page |
| `apps/static/assets/js/decision_trees_data.js`, `decision_tree_prototype.html` (here) | Generated; do not edit by hand |
| `index.html` (here) | Mock toolbox page around the component |
