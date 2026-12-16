"""Interface de linha de comando (CLI) para o agente de revisão de código."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Sequence

from code_review_agent.agent import CodeReviewAgent
from code_review_agent.config import DEFAULT_MAX_TURNS, AgentConfig


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="code-review-agent",
        description="Agente especialista em programação e revisão de código com Gemini.",
    )
    parser.add_argument(
        "--workspace",
        type=Path,
        default=Path.cwd(),
        help="Diretório raiz do repositório a analisar (padrão: diretório atual).",
    )
    parser.add_argument(
        "--model",
        default=None,
        help="Modelo Gemini a usar (padrão: GEMINI_MODEL ou gemini-2.5-flash).",
    )
    parser.add_argument(
        "--max-turns",
        type=int,
        default=DEFAULT_MAX_TURNS,
        help=f"Número máximo de passos com ferramentas (padrão: {DEFAULT_MAX_TURNS}).",
    )
    parser.add_argument(
        "--allow-exec",
        action="store_true",
        help="Permite que o agente execute comandos de teste/linter via run_checks.",
    )
    parser.add_argument(
        "--quiet-tools",
        action="store_true",
        help="Oculta o log das chamadas de ferramentas no stderr.",
    )

    subparsers = parser.add_subparsers(dest="command", required=True)

    review_cmd = subparsers.add_parser(
        "review",
        help="Revisa um arquivo ou diretório específico do projeto.",
    )
    review_cmd.add_argument(
        "target",
        nargs="?",
        default=".",
        help="Arquivo ou diretório relativo ao workspace (padrão: '.').",
    )
    review_cmd.add_argument(
        "--focus",
        default="",
        help="Foco adicional da revisão (ex.: 'segurança e SQL injection').",
    )

    diff_cmd = subparsers.add_parser(
        "diff",
        help="Revisa alterações do Git (working tree, staged ou contra uma branch).",
    )
    diff_cmd.add_argument(
        "--staged",
        action="store_true",
        help="Analisa apenas alterações em stage (`git diff --staged`).",
    )
    diff_cmd.add_argument(
        "--base",
        default="",
        help="Referência Git para comparação (ex.: main, HEAD~1).",
    )
    diff_cmd.add_argument(
        "--focus",
        default="",
        help="Foco adicional da revisão.",
    )

    subparsers.add_parser(
        "chat",
        help="Inicia uma sessão interativa para tirar dúvidas e revisar código.",
    )

    return parser


def _build_review_prompt(target: str, focus: str) -> str:
    extra = f"\nFoco específico solicitado: {focus}" if focus else ""
    return (
        f"Faça uma revisão técnica completa do alvo `{target}` dentro do workspace. "
        "Use `list_files`, `read_file` e `search_code` para inspecionar o código e seu contexto "
        "antes de concluir."
        f"{extra}"
    )


def _build_diff_prompt(staged: bool, base: str, focus: str) -> str:
    scope_parts: list[str] = []
    if staged:
        scope_parts.append("staged=True")
    if base:
        scope_parts.append(f"target='{base}'")
    scope = ", ".join(scope_parts) if scope_parts else "alterações locais não commitadas"
    extra = f"\nFoco específico solicitado: {focus}" if focus else ""
    return (
        f"Revise as alterações do Git ({scope}). "
        "Comece chamando `git_status` e `git_diff`, depois use `read_file` e `search_code` "
        "nos arquivos modificados para entender todo o contexto."
        f"{extra}"
    )


def _print_tool_trace(name: str, args: dict[str, object], result: dict[str, object]) -> None:
    status = "erro" if "error" in result else "ok"
    formatted_args = ", ".join(f"{k}={v!r}" for k, v in args.items())
    print(f"[tool:{status}] {name}({formatted_args})", file=sys.stderr)


def _run_chat(agent: CodeReviewAgent) -> int:
    print("Sessão interativa iniciada. Digite 'sair' ou Ctrl+D para encerrar.\n")
    while True:
        try:
            user_input = input("você> ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nEncerrando.")
            return 0

        if not user_input:
            continue
        if user_input.lower() in {"sair", "exit", "quit"}:
            print("Encerrando.")
            return 0

        try:
            reply = agent.chat_turn(user_input)
        except RuntimeError as exc:
            print(f"Erro: {exc}", file=sys.stderr)
            return 1
        print(f"\nagente>\n{reply}\n")


def main(argv: Sequence[str] | None = None) -> int:
    """Ponto de entrada principal da CLI."""
    parser = _build_parser()
    args = parser.parse_args(argv)

    config = AgentConfig.from_env(
        workspace_root=args.workspace,
        model=args.model,
        max_turns=args.max_turns,
        allow_exec=args.allow_exec,
    )
    callback = None if args.quiet_tools else _print_tool_trace
    agent = CodeReviewAgent(config=config, on_tool_call=callback)

    if args.command == "chat":
        return _run_chat(agent)

    if args.command == "review":
        prompt = _build_review_prompt(args.target, args.focus)
    elif args.command == "diff":
        prompt = _build_diff_prompt(args.staged, args.base, args.focus)
    else:
        parser.error(f"Comando desconhecido: {args.command}")
        return 2

    try:
        output = agent.run(prompt)
    except RuntimeError as exc:
        print(f"Erro: {exc}", file=sys.stderr)
        return 1

    print(output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
