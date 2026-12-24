import json

import relate
from conftest import _git
from whygraph import mcp
from whygraph.build import build
from whygraph.query import WhyGraph


def test_changes_with_short_limit_is_prefix(tmp_path):
    _git(tmp_path, "init", "-q", "-b", "main")
    key = "src/foo.py"
    history_first = "archive/src_foo.py"
    fused_first = "src/foo-utility.py"
    for i, peer in enumerate([history_first, history_first, fused_first], 1):
        for name in (key, peer):
            file = tmp_path / name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(f"{i}\n")
        _git(tmp_path, "add", ".")
        _git(tmp_path, "-c", "user.name=Fixture", "-c", "user.email=fixture@example.invalid",
             "commit", "-qm", f"change {i}")
    db = relate.connect(":memory:")
    build(str(tmp_path), "HEAD", ":memory:", db=db)
    w = WhyGraph(db=db)

    def ask(limit):
        response = mcp.handle(w, {
            "jsonrpc": "2.0", "id": 1, "method": "tools/call",
            "params": {"name": "changes_with", "arguments": {"path": key, "limit": limit}},
        })
        return json.loads(response["result"]["content"][0]["text"])

    try:
        assert [r["path"] for r in w.cochange(key, 2)] == [history_first, fused_first]
        assert ask(0) == []
        long = ask(2)
        assert long[0] == {"path": fused_first, "commits": 1,
                           "signals": ["co-changed", "same folder", "similar name"]}
        assert ask(1) == long[:1] == ask(10)[:1]
    finally:
        w.close()
