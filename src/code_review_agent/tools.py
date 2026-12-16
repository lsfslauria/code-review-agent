"""Ferramentas seguras de inspeção de workspace e Git para o agente."""

from __future__ import annotations

import re
import shlex
import subprocess
from pathlib import Path
from typing import Any, Callable

IGNORED_DIRS = {
    ".git",
    ".hg",
    ".svn",
    ".venv",
    "venv",
    "__pycache__",
    "node_modules",
    "dist",
    "build",
    ".pytest_cache",
    ".mypy_cache",
    ".ruff_cache",
}

MAX_OUTPUT_CHARS = 24_000


def _truncate_text(text: str, limit: int = MAX_OUTPUT_CHARS) -> tuple[str, bool]:
    """Limita o tamanho de saídas longas para proteger a janela de contexto."""
    if len(text) <= limit:
        return text, False
    truncated = text[:limit] + f"\n... [saída truncada em {limit} caracteres]"
    return truncated, True


class WorkspaceToolkit:
    """Conjunto de ferramentas restritas a um diretório raiz de trabalho."""

    def __init__(self, workspace_root: Path, allow_exec: bool = False) -> None:
        self.workspace_root = workspace_root.resolve()
        self.allow_exec = allow_exec

    def _resolve_path(self, relative_path: str) -> Path:
        """Resolve um caminho garantindo que permaneça dentro do workspace_root."""
        candidate = (self.workspace_root / relative_path).resolve()
        try:
            candidate.relative_to(self.workspace_root)
        except ValueError as exc:
            raise ValueError(
                f"Acesso negado: '{relative_path}' está fora do workspace ({self.workspace_root})."
            ) from exc
        return candidate

    def _run_subprocess(self, args: list[str], timeout: int = 20) -> dict[str, Any]:
        """Executa um subprocesso dentro do workspace e captura stdout/stderr."""
        try:
            proc = subprocess.run(
                args,
                cwd=self.workspace_root,
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
        except FileNotFoundError:
            return {"ok": False, "error": f"Executável não encontrado: {args[0]}"}
        except subprocess.TimeoutExpired:
            return {"ok": False, "error": f"Comando excedeu o tempo limite de {timeout}s."}

        stdout, out_trunc = _truncate_text(proc.stdout)
        stderr, err_trunc = _truncate_text(proc.stderr, limit=4_000)
        return {
            "ok": proc.returncode == 0,
            "returncode": proc.returncode,
            "stdout": stdout,
            "stderr": stderr,
            "truncated": out_trunc or err_trunc,
        }

    def list_files(self, directory: str = ".", max_entries: int = 200) -> dict[str, Any]:
        """Lista arquivos do repositório a partir de um diretório relativo.

        Args:
            directory: Diretório relativo à raiz do workspace (padrão ".").
            max_entries: Número máximo de caminhos retornados.
        """
        try:
            base = self._resolve_path(directory)
        except ValueError as exc:
            return {"error": str(exc)}

        if not base.exists():
            return {"error": f"Diretório não encontrado: {directory}"}
        if not base.is_dir():
            return {"error": f"O caminho não é um diretório: {directory}"}

        files: list[str] = []
        truncated = False
        limit = max(1, min(max_entries, 1000))

        for path in sorted(base.rglob("*")):
            rel = path.relative_to(self.workspace_root)
            if any(part in IGNORED_DIRS for part in rel.parts):
                continue
            if path.is_file():
                files.append(rel.as_posix())
                if len(files) >= limit:
                    truncated = True
                    break

        return {
            "directory": directory,
            "count": len(files),
            "truncated": truncated,
            "files": files,
        }

    def read_file(
        self,
        path: str,
        start_line: int = 1,
        end_line: int = 200,
    ) -> dict[str, Any]:
        """Lê um trecho numerado de um arquivo texto no workspace.

        Args:
            path: Caminho relativo do arquivo a ser lido.
            start_line: Linha inicial (base 1).
            end_line: Linha final inclusiva (máximo de 400 linhas por leitura).
        """
        try:
            target = self._resolve_path(path)
        except ValueError as exc:
            return {"error": str(exc)}

        if not target.is_file():
            return {"error": f"Arquivo não encontrado: {path}"}

        start = max(1, start_line)
        end = min(max(start, end_line), start + 399)

        try:
            raw_lines = target.read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError as exc:
            return {"error": f"Falha ao ler '{path}': {exc}"}

        total_lines = len(raw_lines)
        selected = raw_lines[start - 1 : end]
        numbered = "\n".join(
            f"{idx}: {line}" for idx, line in enumerate(selected, start=start)
        )
        content, truncated = _truncate_text(numbered)
        return {
            "path": path,
            "start_line": start,
            "end_line": min(end, total_lines),
            "total_lines": total_lines,
            "truncated": truncated,
            "content": content,
        }

    def search_code(
        self,
        pattern: str,
        directory: str = ".",
        max_results: int = 50,
    ) -> dict[str, Any]:
        """Busca uma expressão regular nos arquivos texto do workspace.

        Args:
            pattern: Padrão regex ou texto simples a buscar.
            directory: Subdiretório relativo onde buscar (padrão ".").
            max_results: Limite máximo de correspondências retornadas.
        """
        try:
            base = self._resolve_path(directory)
            regex = re.compile(pattern)
        except (ValueError, re.error) as exc:
            return {"error": str(exc)}

        if not base.exists():
            return {"error": f"Diretório não encontrado: {directory}"}

        matches: list[dict[str, Any]] = []
        limit = max(1, min(max_results, 200))
        truncated = False

        candidates = [base] if base.is_file() else sorted(base.rglob("*"))
        for file_path in candidates:
            if not file_path.is_file():
                continue
            rel = file_path.relative_to(self.workspace_root)
            if any(part in IGNORED_DIRS for part in rel.parts):
                continue
            try:
                text = file_path.read_text(encoding="utf-8")
            except (UnicodeDecodeError, OSError):
                continue

            for line_no, line in enumerate(text.splitlines(), start=1):
                if regex.search(line):
                    matches.append(
                        {
                            "file": rel.as_posix(),
                            "line": line_no,
                            "text": line.strip()[:300],
                        }
                    )
                    if len(matches) >= limit:
                        truncated = True
                        break
            if truncated:
                break

        return {
            "pattern": pattern,
            "count": len(matches),
            "truncated": truncated,
            "matches": matches,
        }

    def git_status(self) -> dict[str, Any]:
        """Retorna o status atual do repositório Git (branch e arquivos alterados)."""
        res = self._run_subprocess(["git", "status", "--short", "--branch"])
        if not res["ok"]:
            return {"error": res.get("stderr") or res.get("error") or "Falha ao executar git status."}
        return {"status": res["stdout"].strip() or "Working tree limpo."}

    def git_diff(self, staged: bool = False, target: str = "") -> dict[str, Any]:
        """Retorna o git diff das alterações locais ou em comparação a uma referência.

        Args:
            staged: Se True, mostra apenas alterações em stage (`--staged`).
            target: Referência opcional (ex.: `main`, `HEAD~1`) para comparar.
        """
        cmd = ["git", "diff"]
        if staged:
            cmd.append("--staged")
        if target:
            if target.startswith("-"):
                return {"error": "Parâmetro 'target' inválido."}
            cmd.append(target)

        res = self._run_subprocess(cmd)
        if not res["ok"]:
            return {"error": res.get("stderr") or res.get("error") or "Falha ao executar git diff."}

        diff_text = res["stdout"]
        if not diff_text.strip():
            return {"diff": "", "message": "Nenhuma alteração encontrada no diff."}
        return {"diff": diff_text, "truncated": res["truncated"]}

    def run_checks(self, command: str) -> dict[str, Any]:
        """Executa um comando de verificação (testes/linter) se habilitado via --allow-exec.

        Args:
            command: Comando shell simples (ex.: "pytest" ou "python3 -m unittest").
        """
        if not self.allow_exec:
            return {
                "error": (
                    "Execução de comandos desabilitada por segurança. "
                    "Rode o CLI com `--allow-exec` para permitir testes/linters."
                )
            }
        try:
            parts = shlex.split(command.strip())
        except ValueError as exc:
            return {"error": f"Comando inválido: {exc}"}
        if not parts:
            return {"error": "Comando vazio."}
        return self._run_subprocess(parts, timeout=60)

    def as_callables(self) -> list[Callable[..., dict[str, Any]]]:
        """Retorna a lista de ferramentas expostas ao modelo Gemini."""
        tools: list[Callable[..., dict[str, Any]]] = [
            self.list_files,
            self.read_file,
            self.search_code,
            self.git_status,
            self.git_diff,
        ]
        if self.allow_exec:
            tools.append(self.run_checks)
        return tools
