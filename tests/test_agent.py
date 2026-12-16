"""Testes unitários para CodeReviewAgent, configuração e CLI."""

from __future__ import annotations

import os
import tempfile
import unittest
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from unittest.mock import patch

from code_review_agent.agent import CodeReviewAgent
from code_review_agent.cli import _build_diff_prompt, _build_parser, _build_review_prompt
from code_review_agent.config import AgentConfig


@dataclass
class _FakeCall:
    name: str
    args: dict[str, Any]


@dataclass
class _FakeCandidate:
    content: dict[str, Any]


@dataclass
class _FakeResponse:
    text: str = ""
    function_calls: list[_FakeCall] | None = None
    candidates: list[_FakeCandidate] | None = None


class _FakeModels:
    def __init__(self, responses: list[_FakeResponse]) -> None:
        self._responses = list(responses)
        self.calls: list[dict[str, Any]] = []

    def generate_content(self, **kwargs: Any) -> _FakeResponse:
        self.calls.append(kwargs)
        return self._responses.pop(0)


class _FakeClient:
    def __init__(self, responses: list[_FakeResponse]) -> None:
        self.models = _FakeModels(responses)


class AgentAndCliTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp_dir.name)
        (self.root / "main.py").write_text("print('hello')\n", encoding="utf-8")

    def tearDown(self) -> None:
        self.tmp_dir.cleanup()

    def test_agent_executes_tool_calling_loop(self) -> None:
        fake_client = _FakeClient(
            [
                _FakeResponse(
                    function_calls=[_FakeCall(name="list_files", args={"directory": "."})],
                    candidates=[_FakeCandidate(content={"role": "model", "parts": ["call1"]})],
                ),
                _FakeResponse(
                    function_calls=[
                        _FakeCall(
                            name="read_file",
                            args={"path": "main.py", "start_line": 1, "end_line": 10},
                        )
                    ],
                    candidates=[_FakeCandidate(content={"role": "model", "parts": ["call2"]})],
                ),
                _FakeResponse(
                    text="Resumo: código simples e sem bugs.",
                    function_calls=[],
                    candidates=[_FakeCandidate(content={"role": "model", "parts": ["done"]})],
                ),
            ]
        )

        traces: list[tuple[str, dict[str, Any], dict[str, Any]]] = []
        config = AgentConfig(workspace_root=self.root, api_key="fake-key")
        agent = CodeReviewAgent(
            config=config,
            client=fake_client,
            on_tool_call=lambda name, args, res: traces.append((name, args, res)),
        )

        output = agent.run("Revise o projeto")
        self.assertEqual(output, "Resumo: código simples e sem bugs.")
        self.assertEqual([t[0] for t in traces], ["list_files", "read_file"])
        self.assertIn("1: print('hello')", traces[1][2]["content"])
        self.assertEqual(len(fake_client.models.calls), 3)

    def test_agent_handles_unknown_tool_and_preserves_chat_history(self) -> None:
        fake_client = _FakeClient(
            [
                _FakeResponse(
                    function_calls=[_FakeCall(name="nonexistent_tool", args={})],
                    candidates=[_FakeCandidate(content={"role": "model", "parts": ["bad_call"]})],
                ),
                _FakeResponse(
                    text="Ok, corrigido.",
                    function_calls=[],
                    candidates=[_FakeCandidate(content={"role": "model", "parts": ["reply1"]})],
                ),
                _FakeResponse(
                    text="Segunda resposta.",
                    function_calls=[],
                    candidates=[_FakeCandidate(content={"role": "model", "parts": ["reply2"]})],
                ),
            ]
        )
        traces: list[dict[str, Any]] = []
        config = AgentConfig(workspace_root=self.root, api_key="fake-key")
        agent = CodeReviewAgent(
            config=config,
            client=fake_client,
            on_tool_call=lambda _n, _a, res: traces.append(res),
        )

        first = agent.chat_turn("Oi")
        second = agent.chat_turn("E agora?")
        self.assertEqual(first, "Ok, corrigido.")
        self.assertEqual(second, "Segunda resposta.")
        self.assertIn("Ferramenta desconhecida", traces[0]["error"])
        self.assertEqual(len(agent.history), 6)

    def test_agent_raises_when_max_turns_exceeded(self) -> None:
        fake_client = _FakeClient(
            [
                _FakeResponse(
                    function_calls=[_FakeCall(name="list_files", args={})],
                    candidates=[_FakeCandidate(content={"role": "model", "parts": ["loop"]})],
                )
                for _ in range(2)
            ]
        )
        config = AgentConfig(workspace_root=self.root, max_turns=2, api_key="fake-key")
        agent = CodeReviewAgent(config=config, client=fake_client)

        with self.assertRaises(RuntimeError):
            agent.run("Loop infinito")

    def test_config_loads_dotenv_without_overwriting_env(self) -> None:
        env_file = self.root / ".env"
        env_file.write_text("GEMINI_API_KEY=from_file\nGEMINI_MODEL=gemini-2.5-pro\n", encoding="utf-8")

        old_cwd = Path.cwd()
        try:
            os.chdir(self.root)
            with patch.dict(os.environ, {"GEMINI_API_KEY": "from_env"}, clear=True):
                cfg = AgentConfig.from_env(workspace_root=self.root)
                self.assertEqual(cfg.api_key, "from_env")
                self.assertEqual(cfg.model, "gemini-2.5-pro")
        finally:
            os.chdir(old_cwd)

    def test_cli_parser_and_prompt_builders(self) -> None:
        parser = _build_parser()
        args = parser.parse_args(["--allow-exec", "diff", "--staged", "--focus", "XSS"])
        self.assertTrue(args.allow_exec)
        self.assertEqual(args.command, "diff")
        self.assertTrue(args.staged)
        self.assertIn("staged=True", _build_diff_prompt(args.staged, args.base, args.focus))
        self.assertIn("XSS", _build_review_prompt("app.py", "XSS"))


if __name__ == "__main__":
    unittest.main()
