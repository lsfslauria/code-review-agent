"""Configuração e carregamento de variáveis de ambiente do agente."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

DEFAULT_MODEL = "gemini-2.5-flash"
DEFAULT_MAX_TURNS = 15


def load_dotenv(dotenv_path: Path | None = None) -> None:
    """Carrega variáveis de um arquivo .env sem sobrescrever as já definidas."""
    path = dotenv_path or Path.cwd() / ".env"
    if not path.is_file():
        return

    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = value


@dataclass(frozen=True)
class AgentConfig:
    """Parâmetros de execução do agente de revisão de código."""

    workspace_root: Path
    model: str = DEFAULT_MODEL
    max_turns: int = DEFAULT_MAX_TURNS
    temperature: float = 0.2
    allow_exec: bool = False
    api_key: str | None = None

    @classmethod
    def from_env(
        cls,
        workspace_root: Path | None = None,
        model: str | None = None,
        max_turns: int = DEFAULT_MAX_TURNS,
        allow_exec: bool = False,
    ) -> AgentConfig:
        """Cria uma configuração a partir de argumentos e variáveis de ambiente."""
        load_dotenv()
        resolved_root = (workspace_root or Path.cwd()).resolve()
        resolved_model = model or os.environ.get("GEMINI_MODEL") or DEFAULT_MODEL
        api_key = os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY")
        return cls(
            workspace_root=resolved_root,
            model=resolved_model,
            max_turns=max_turns,
            allow_exec=allow_exec,
            api_key=api_key,
        )
