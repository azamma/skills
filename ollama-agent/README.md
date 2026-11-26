<img src="assets/readme/hero.svg?v=2" width="100%" alt="ollama-agent: Claude Code completo, con tools y MCP, sobre modelos de Ollama como DeepSeek, GLM, Kimi, Qwen y gpt-oss">

# ollama-agent

Correr un agente de Claude Code completo (herramientas, servidores MCP, lectura y escritura de archivos, varias vueltas) sobre un modelo que no es de Anthropic: DeepSeek, GLM, Kimi, Qwen, gpt-oss o cualquier `*:cloud` de Ollama.

## Qué hace

Ollama expone una API compatible con la de Anthropic en `http://localhost:11434`, para modelos locales y para los de Ollama Cloud. La skill lanza `claude -p` apuntado ahí, así el modelo recibe todo el harness de Claude Code y no solo un prompt. El tool `Agent` de Claude Code no puede hacerlo: su campo `model` solo acepta modelos de Anthropic.

Sirve para delegar trabajo acotado y bien especificado que necesita herramientas:

- leer código y citar `archivo:línea` para un plan o un premortem;
- replicar un diseño aprobado en un archivo de diseño por MCP;
- revisar un diff contra una checklist;
- correr varios agentes baratos en paralelo, cada uno sin ver al otro.

Para tareas de solo texto, donde todo el input entra en el prompt (resumir, clasificar, reescribir), conviene una llamada directa a `/api/chat` de Ollama.

## Instalación

Hace falta:

- [Claude Code](https://docs.claude.com/en/docs/claude-code).
- [Ollama](https://ollama.com) corriendo. Para los modelos `:cloud`, una cuenta con sesión iniciada (`ollama signin`).
- [uv](https://docs.astral.sh/uv/) para lanzar el script. Sin uv también corre con Python 3.9 o más nuevo: el script no tiene dependencias.

Copiá la carpeta de la skill a tu directorio de skills de Claude Code:

```bash
git clone https://github.com/azamma/skills.git
cp -r skills/ollama-agent ~/.claude/skills/
```

En Windows el destino es `%USERPROFILE%\.claude\skills\`. El script está pensado para correr igual en macOS, Linux y Windows; hasta ahora solo se probó en macOS.

## Cómo usarla

Dentro de Claude Code se activa sola cuando pedís "mandá a un DeepSeek / GLM / Kimi" o nombrás un modelo de Ollama para trabajo con herramientas.

A mano, desde la carpeta de la skill. Primero una prueba de que el modelo responde:

```bash
echo "Reply with the single word: pong" | uv run scripts/ollama_agent.py run deepseek-v4.1-flash:cloud -
```

```text
pong

[ollama-agent] turns=1 is_error=False subtype=success session=… out=…/ollama-agent-ab12cd34/run.out
```

Después una tarea real. Escribí la spec en un archivo; es lo único que ve el modelo:

```markdown
You are working in /path/to/repo. Draft a migration plan for the payments module.
Read first: docs/architecture.md. Rules: cite file:line for every claim.
Touch only: /path/to/out/plan.md. Leave untouched: everything in the repo.
Verify: every cited file exists.
Write your report in Spanish to /path/to/out/plan.md: summary, steps, risks.
```

```bash
uv run scripts/ollama_agent.py run glm-5.3-flash:cloud spec.md plan \
  --tools "Read Grep Glob Write" --max-turns 200
```

El JSON completo queda en `plan.out` y los errores en `plan.err`, en la carpeta actual. Sin prefijo, el script escribe en un directorio temporal privado e imprime la ruta. Evitá prefijos en directorios compartidos como `/tmp`. El comando termina con código 1 si el agente reporta error.

Para ver qué modelos hay (locales y catálogo de Ollama Cloud):

```bash
uv run scripts/ollama_agent.py models
```

## Configuración

| Variable | Por defecto | Qué controla |
|---|---|---|
| `OLLAMA_AGENT_MAX` | `3` | Cuántos agentes corren a la vez en la máquina. Los demás esperan su turno. |
| `OLLAMA_AGENT_URL` | `http://localhost:11434` | Otro gateway compatible con la API de Anthropic. |
| `OLLAMA_AGENT_KEY` | `ollama` | Clave del gateway, si pide una real. |

El tope existe porque cada agente es un Claude Code completo: lanzar muchos juntos satura la CPU. Si `--tools` no nombra ninguna herramienta `mcp__`, el agente arranca sin levantar tus servidores MCP.

## Lo que hay que saber

- **Los modelos `:cloud` corren en los servidores de Ollama.** La spec y cada archivo o salida de herramienta que el agente lea salen de tu máquina. Para código o datos privados, pedí permiso o usá un modelo local.
- **Mínimas herramientas.** Las herramientas que nombrás en `--tools` son las únicas que tiene el agente; el resto se le quita. Un plan o una revisión llevan `Read Grep Glob Write`, con la ruta de salida escrita en la spec.
- **Un solo escritor por recurso compartido** (un archivo de diseño, el índice de git); los lectores pueden ir en paralelo.
- **El resultado es una afirmación.** Verificá las citas, corré los tests, mirá el PNG exportado.
- **Ruido esperado en `.err`:** `[claude-code:unrecognized_model]` y "claude.ai connectors are disabled". El costo que trae el JSON está calculado con precios de Anthropic; Ollama Cloud cobra a su manera.
