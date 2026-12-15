import asyncio
import pytest
from assistant_app.agent import run_turn
from assistant_app.catalog import RECORDS
from ops.sync_github import sections

def test_screenshot_followup():
    history = [{"role":"user","content":"list all the projects don by this guy"},
               {"role":"assistant","content":"The projects listed by Nihad are:"}]
    result,calls,_ = asyncio.run(run_turn(None,None,[],"share me the list please",history,""))
    assert set(result["sources"]) == {r["id"] for r in RECORDS.values() if r.get("repo")}
    assert calls == 0

def test_long_manifest_line_is_preserved():
    body="A"*2400
    chunks=list(sections("# Dependencies\n"+body))
    assert "".join(text for heading,text in chunks)==body
    assert all(heading=="Dependencies" and len(text)<=1000 for heading,text in chunks)

