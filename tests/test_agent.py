from doc_agent.agent import DocAgent
from doc_agent.cli import main
from doc_agent.llm import ScriptedLLM, final_turn, tool_turn
from doc_agent.tools import RepoTools


def tools_for(tmp_path, approve=lambda c: (True, "")):
    (tmp_path / "main.py").write_text("print('hi')\n")
    return RepoTools(tmp_path, tmp_path / "ARCH.md", approve)


def test_agent_explores_then_writes(tmp_path):
    llm = ScriptedLLM(
        [
            tool_turn(("list_files", {"path": ".", "depth": 1})),
            tool_turn(("read_file", {"path": "main.py", "start_line": 1, "end_line": 10})),
            tool_turn(("write_document", {"content": "# Doc\n`main.py` prints hi."})),
        ]
    )
    result = DocAgent(llm, tools_for(tmp_path)).run()
    assert result.status == "written"
    assert result.files_read == ["main.py"]
    assert (tmp_path / "ARCH.md").exists()


def test_declined_draft_feedback_reaches_the_model(tmp_path):
    answers = iter([(False, "Add a Mermaid diagram"), (True, "")])
    llm = ScriptedLLM(
        [
            tool_turn(("write_document", {"content": "v1"})),
            tool_turn(("write_document", {"content": "v2 with diagram"})),
        ]
    )
    result = DocAgent(llm, tools_for(tmp_path, lambda c: next(answers))).run()
    feedback = llm.requests[1]["messages"][-1]["content"][0]["content"]
    assert "Add a Mermaid diagram" in feedback
    assert result.status == "written"
    assert (tmp_path / "ARCH.md").read_text() == "v2 with diagram"


def test_bad_arguments_become_tool_errors(tmp_path):
    llm = ScriptedLLM([tool_turn(("read_file", {"path": "main.py"})), final_turn("giving up")])
    result = DocAgent(llm, tools_for(tmp_path)).run()
    assert llm.requests[1]["messages"][-1]["content"][0]["is_error"] is True
    assert result.status == "no_document"


def test_step_limit(tmp_path):
    llm = ScriptedLLM([tool_turn(("list_files", {"path": ".", "depth": 1})) for _ in range(3)])
    assert DocAgent(llm, tools_for(tmp_path), max_steps=3).run().status == "max_steps"


def test_demo_end_to_end(tmp_path):
    out = tmp_path / "ARCHITECTURE.md"
    assert main([".", "--demo", "--yes", "-o", str(out)]) == 0
    assert "flowchart" in out.read_text()
