"""Núcleo do agente de revisão de código com loop de function calling."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from code_review_agent.config import AgentConfig
from code_review_agent.prompts import CODE_REVIEW_SYSTEM_PROMPT
from code_review_agent.tools import WorkspaceToolkit

ToolCallback = Callable[[str, dict[str, Any], dict[str, Any]], None]


def _load_genai_types() -> Any:
    """Importa `google.genai.types` sob demanda."""
    try:
        from google.genai import types
    except ImportError as exc:
        raise RuntimeError(
            "Dependência 'google-genai' não encontrada. Instale com: pip install google-genai"
        ) from exc
    return types


def _create_genai_client(api_key: str | None) -> Any:
    """Instancia o cliente oficial do Google GenAI SDK."""
    try:
        from google import genai
    except ImportError as exc:
        raise RuntimeError(
            "Dependência 'google-genai' não encontrada. Instale com: pip install google-genai"
        ) from exc

    if not api_key:
        raise RuntimeError(
            "GEMINI_API_KEY não configurada. Defina no ambiente ou em um arquivo .env."
        )
    return genai.Client(api_key=api_key)


@dataclass
class _FallbackPart:
    """Representação mínima usada apenas em testes sem google-genai instalado."""

    text: str | None = None
    function_response: dict[str, Any] | None = None


@dataclass
class _FallbackContent:
    """Representação mínima de Content usada apenas em testes sem google-genai."""

    role: str
    parts: list[Any]


class CodeReviewAgent:
    """Agente especialista em programação e code review usando Gemini."""

    def __init__(
        self,
        config: AgentConfig,
        toolkit: WorkspaceToolkit | None = None,
        client: Any = None,
        system_prompt: str = CODE_REVIEW_SYSTEM_PROMPT,
        on_tool_call: ToolCallback | None = None,
    ) -> None:
        self.config = config
        self.toolkit = toolkit or WorkspaceToolkit(
            workspace_root=config.workspace_root,
            allow_exec=config.allow_exec,
        )
        self._client = client
        self.system_prompt = system_prompt
        self.on_tool_call = on_tool_call
        self._tool_map: dict[str, Callable[..., dict[str, Any]]] = {
            fn.__name__: fn for fn in self.toolkit.as_callables()
        }
        self.history: list[Any] = []

    @property
    def client(self) -> Any:
        """Retorna o cliente GenAI, criando-o sob demanda."""
        if self._client is None:
            self._client = _create_genai_client(self.config.api_key)
        return self._client

    def _build_user_content(self, prompt: str, types_mod: Any | None) -> Any:
        if types_mod is None:
            return _FallbackContent(role="user", parts=[_FallbackPart(text=prompt)])
        return types_mod.Content(
            role="user",
            parts=[types_mod.Part.from_text(text=prompt)],
        )

    def _build_tool_content(
        self,
        responses: list[tuple[str, dict[str, Any]]],
        types_mod: Any | None,
    ) -> Any:
        if types_mod is None:
            parts = [
                _FallbackPart(function_response={"name": name, "response": result})
                for name, result in responses
            ]
            return _FallbackContent(role="tool", parts=parts)

        parts = [
            types_mod.Part.from_function_response(name=name, response=result)
            for name, result in responses
        ]
        return types_mod.Content(role="tool", parts=parts)

    def _build_config(self, types_mod: Any | None) -> Any:
        tools = list(self._tool_map.values())
        if types_mod is None:
            return {
                "system_instruction": self.system_prompt,
                "tools": tools,
                "temperature": self.config.temperature,
            }
        return types_mod.GenerateContentConfig(
            system_instruction=self.system_prompt,
            tools=tools,
            temperature=self.config.temperature,
            automatic_function_calling=types_mod.AutomaticFunctionCallingConfig(
                disable=True
            ),
        )

    def _execute_tool(self, name: str, args: dict[str, Any] | None) -> dict[str, Any]:
        fn = self._tool_map.get(name)
        if fn is None:
            result: dict[str, Any] = {"error": f"Ferramenta desconhecida: {name}"}
        else:
            try:
                result = fn(**(args or {}))
            except TypeError as exc:
                result = {"error": f"Argumentos inválidos para '{name}': {exc}"}
            except Exception as exc:  # noqa: BLE001
                result = {"error": f"Erro ao executar '{name}': {exc}"}

        if self.on_tool_call is not None:
            self.on_tool_call(name, args or {}, result)
        return result

    def _get_types_module(self) -> Any | None:
        if self._client is None:
            return _load_genai_types()
        try:
            return _load_genai_types()
        except RuntimeError:
            return None

    def run(self, prompt: str, reset_history: bool = True) -> str:
        """Executa uma tarefa ou revisão completa, resolvendo chamadas de ferramentas."""
        if reset_history:
            self.history = []

        types_mod = self._get_types_module()
        client = self.client
        gen_config = self._build_config(types_mod)

        self.history.append(self._build_user_content(prompt, types_mod))

        for _ in range(self.config.max_turns):
            response = client.models.generate_content(
                model=self.config.model,
                contents=self.history,
                config=gen_config,
            )

            candidates = getattr(response, "candidates", None) or []
            if candidates and getattr(candidates[0], "content", None) is not None:
                self.history.append(candidates[0].content)

            function_calls = getattr(response, "function_calls", None) or []
            if not function_calls:
                return (getattr(response, "text", None) or "").strip()

            tool_results: list[tuple[str, dict[str, Any]]] = []
            for call in function_calls:
                raw_args = getattr(call, "args", None)
                parsed_args = dict(raw_args) if raw_args else {}
                result = self._execute_tool(call.name, parsed_args)
                tool_results.append((call.name, result))

            self.history.append(self._build_tool_content(tool_results, types_mod))

        raise RuntimeError(
            f"O agente atingiu o limite máximo de {self.config.max_turns} iterações."
        )

    def chat_turn(self, message: str) -> str:
        """Envia uma mensagem preservando o histórico da conversa."""
        return self.run(message, reset_history=False)
