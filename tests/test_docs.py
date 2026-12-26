"""Published numbers must come from `results/`."""

import json
import re

import pytest

from evaluation.report import ROOT
from queryproof.report import load_report

DOCS = ["README.md", "docs/model-card.md", "docs/report.md", "web/how.html"]
# Stated in the text, but not shares that a file in results/ holds.
KNOWN = {
    "52.8%",  # Annotation errors found by Jin et al.
    "95%",  # Interval width.
    "80%",  # The target, and attempts with a right query in agent-val.json's traces.
    "30%",  # Mini-Dev queries with a WITH clause.
    "88%",  # The confidence the app shows for 9 of 9 votes, from agent.py.
}


def shares(value):
    """Every number in a result file, except those of single questions."""
    if isinstance(value, dict):
        for key, inner in value.items():
            if key != "predictions":
                yield from shares(inner)
    elif isinstance(value, list):
        for inner in value:
            yield from shares(inner)
    elif isinstance(value, (int, float)) and not isinstance(value, bool):
        yield value


@pytest.fixture(scope="module")
def measured():
    files = [f for f in (ROOT / "results").glob("*.json") if f.name != "final-predictions.json"]
    results = [json.loads(file.read_text(encoding="utf-8")) for file in files]
    results.append(load_report(ROOT / "results"))  # Shares worked out from saved counts.
    return {f"{100 * share:.1f}%" for share in shares(results)}


@pytest.mark.parametrize("name", DOCS)
def test_every_percentage_was_measured(name, measured):
    text = (ROOT / name).read_text(encoding="utf-8")
    assert set(re.findall(r"\d+(?:\.\d+)?%", text)) - KNOWN - measured == set()


def test_readme_table_matches_the_final_results():
    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    splits = json.loads((ROOT / "results/final.json").read_text(encoding="utf-8"))["splits"]

    def cell(metric):
        low, high = (f"{100 * end:.1f}" for end in metric["interval"])
        return f"{100 * metric['accuracy']:.1f}% ({low} to {high})"

    for split, label in (("dev", "Standard BIRD dev"), ("test", "BIRD Mini-Dev 2026")):
        row = next(line for line in readme.splitlines() if line.startswith(f"| {label}"))
        base, app = splits[split]["rows"]["base"], splits[split]["rows"]["app"]
        declining = app["declining"]["official"]
        assert cell(base["official"]) in row
        assert f"**{cell(app['official'])}**" in row
        assert f"| {100 * declining['coverage']:.1f}% |" in row
        assert f"{100 * declining['accuracy']:.1f}%" in row


@pytest.mark.parametrize("name", DOCS)
def test_local_links_lead_somewhere(name):
    file = ROOT / name
    for target in re.findall(r"\]\((?!https?://)([^)#]+)\)", file.read_text(encoding="utf-8")):
        assert (file.parent / target).exists(), target
