import pytest
from assistant_app.agent import run_turn
from assistant_app.catalog import RECORDS


@pytest.mark.parametrize("question", [
    "list all project done by this guy", "List all of Nihad’s projects!",
    "List all public repositories",
])
async def test_project_inventory(question):
    result, calls, _ = await run_turn(None, None, [], question, [], "login-page")
    repos = [r for r in RECORDS.values() if r.get("repo")]
    assert calls == 0
    assert set(result["sources"]) == {r["id"] for r in repos}
    assert all("• " + r["repo"] + (" (fork)" if r.get("fork") else "") in result["answer"].splitlines() for r in repos)


@pytest.mark.parametrize(("question","required","excluded"), [
    ("What has Nihad built?", "repo-vk-automobiles", "experience-tcs"),
    ("Which projects has he worked on?", "experience-tcs", "repo-vk-automobiles"),
])
async def test_curated_project_answers(question, required, excluded):
    result, calls, _ = await run_turn(None, None, [], question, [], "")
    assert calls == 0
    assert required in result["sources"] and excluded not in result["sources"]


async def test_ambiguous_project_followup():
    history = [{"role":"assistant", "content":"Recruiter research assistant and VK AutoMobiles"}]
    result, calls, _ = await run_turn(None, None, [], "Which database does it use?", history, "")
    assert calls == 0 and result["outcome"] == "clarification"
