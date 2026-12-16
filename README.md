# Code Review Agent (`code-review-agent`)

Agente de IA especialista em programação e revisão de código desenvolvido em Python com o **Google GenAI SDK** (`google-genai`) e execução local via CLI.

## Recursos

- **Inspeção real do repositório**: o agente usa *function calling* para navegar arquivos (`list_files`), ler trechos numerados (`read_file`), buscar símbolos com regex (`search_code`) e inspecionar alterações Git (`git_status`, `git_diff`).
- **Segurança por padrão**:
  - Todas as leituras de arquivo e buscas ficam restritas ao diretório raiz informado em `--workspace` (proteção contra *path traversal*).
  - Execução de comandos (`run_checks`) fica **desabilitada por padrão** e só é ativada explicitamente com `--allow-exec`.
- **Três modos de uso**:
  - `review`: analisa um arquivo ou diretório específico.
  - `diff`: revisa alterações locais, em *stage* (`--staged`) ou comparadas a outra branch (`--base main`).
  - `chat`: sessão interativa no terminal mantendo o histórico da conversa.

## Instalação

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

## Configuração

Copie `.env.example` para `.env` e adicione sua chave da API Gemini:

```bash
cp .env.example .env
```

Ou exporte no terminal:

```bash
export GEMINI_API_KEY="sua_chave_aqui"
export GEMINI_MODEL="gemini-2.5-flash" # opcional
```

## Exemplos de uso

Revisar um diretório ou arquivo específico:

```bash
code-review-agent --workspace /caminho/do/repo review src/
code-review-agent --workspace /caminho/do/repo review app.py --focus "segurança e tratamento de erros"
```

Revisar alterações Git:

```bash
code-review-agent --workspace /caminho/do/repo diff
code-review-agent --workspace /caminho/do/repo diff --staged
code-review-agent --workspace /caminho/do/repo diff --base main
```

Iniciar chat interativo:

```bash
code-review-agent --workspace /caminho/do/repo chat
```

Permitir que o agente rode testes/linters durante a análise:

```bash
code-review-agent --workspace /caminho/do/repo --allow-exec review .
```

## Testes

```bash
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## GitHub Actions (CI e Revisão Automática de PRs)

O projeto já inclui dois workflows em `.github/workflows/`:

- `ci.yml`: executa a suíte de testes e valida a instalação da CLI em `push` e `pull_request` na branch `main`.
- `pr-review.yml`: executa o `code-review-agent` automaticamente em Pull Requests e publica a revisão como comentário no PR.

### Como ativar no GitHub

1. Crie um repositório vazio no GitHub e envie este código:

```bash
git remote add origin https://github.com/SEU_USUARIO/code-review-agent.git
git push -u origin main
```

2. No repositório no GitHub, acesse **Settings → Secrets and variables → Actions → New repository secret** e crie o secret `GEMINI_API_KEY` com sua chave da API Gemini.
3. (Opcional) Em **Variables**, você pode definir `GEMINI_MODEL` (padrão: `gemini-2.5-flash`).

