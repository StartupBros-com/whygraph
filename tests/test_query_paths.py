from unittest.mock import Mock

import pytest
import relate

from whygraph.mcp import call_tool
from whygraph.query import NotFound, WhyGraph


@pytest.mark.parametrize("target, busy, quiet, foreign", [
    ("new.py", "busy.py", "quiet.py", "docs/foreign.py"),
    ("/new.py", "busy.py", "/quiet.py", "docs/foreign.py"),
    ("docs/new.py", "docs/busy.py", "docs/quiet.py", "busy.py"),
    ("docs//new.py", "docs//busy.py", "docs//quiet.py", "docs/foreign.py"),
    (r"café\src/new.py", r"café\src/busy.py", r"café\src/quiet.py", "café/src/foreign.py"),
])
def test_location_groups_use_the_unmodified_folder(target, busy, quiet, foreign):
    db = Mock()
    db.execute.return_value = [
        {"p": target, "n": 100},
        {"p": quiet, "n": 1},
        {"p": busy, "n": 10},
        {"p": foreign, "n": 99},
    ]
    graph = WhyGraph(db=db)
    assert graph.related_by_location(target)[0] == [busy, quiet]
    assert graph.related_by_location(target, limit=1)[0] == [busy]
    db.execute.assert_called_once()


@pytest.mark.parametrize("path, prefix", [
    ("/new.py", "/"),
    ("docs/new.py", "docs/"),
    ("docs//new.py", "docs//"),
    (r"café\src/new.py", "café\\src/"),
])
def test_owner_and_author_fallback_keep_the_exact_prefix(path, prefix):
    db = Mock()
    db.execute.side_effect = [
        [],
        [{"person": "Reader", "tss": [1]}],
        [],
        [{"person": "Reader", "last_ts": 1}],
    ]
    graph = WhyGraph(db=db)
    graph._meta = {"latest": 1}
    assert graph.owners(path) == [
        {"person": "Reader", "commits": 1, "weight": 1.0, "last_ts": 1, "scope": "folder"}
    ]
    assert graph.recent_authors(path) == [{"person": "Reader", "last_ts": 1}]
    assert [call.args[1] for call in db.execute.call_args_list] == [
        {"p": path}, {"d": prefix}, {"p": path, "n": 3}, {"d": prefix, "n": 3}
    ]


@pytest.fixture
def owner_graph():
    graph = WhyGraph(db=relate.connect(":memory:"))
    try:
        graph.q("CREATE (:Person {name:'Root Author'})-[:AUTHORED]->"
                "(:Commit {ts:10})-[:TOUCHES]->(:File {path:'README.md'})")
        graph.q("CREATE (:Person {name:'Nested Author'})-[:AUTHORED]->"
                "(:Commit {ts:20})-[:TOUCHES]->(:File {path:'docs/README.md'})")
        graph.q("CREATE (:File {path:'NEW.md'}), (:File {path:'docs/NEW.md'})")
        yield graph
    finally:
        graph.close()


def test_root_owner_fallback_excludes_nested_authors(owner_graph):
    owners = call_tool(owner_graph, "who_owns", {"path": "NEW.md"})
    assert [(row["person"], row["scope"]) for row in owners] == [("Root Author", "folder")]


def test_root_recent_author_fallback_excludes_newer_nested_author(owner_graph):
    assert owner_graph.recent_authors("NEW.md", limit=1) == [
        {"person": "Root Author", "last_ts": 10}
    ]


def test_direct_and_nested_owner_paths_and_unknown_file_keep_their_contract(owner_graph):
    for path, expected, scope in [
        ("README.md", "Root Author", "file"),
        ("docs/NEW.md", "Nested Author", "folder"),
    ]:
        owners = call_tool(owner_graph, "who_owns", {"path": path})
        assert [(row["person"], row["scope"]) for row in owners] == [(expected, scope)]
        assert [row["person"] for row in owner_graph.recent_authors(path)] == [expected]
    with pytest.raises(NotFound, match="no file named"):
        call_tool(owner_graph, "who_owns", {"path": "missing.md"})
