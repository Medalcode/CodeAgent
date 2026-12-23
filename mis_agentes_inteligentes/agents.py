import logging
import os
import time

import yaml

# Soporte para .env
try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
except ImportError:
    pass

import typing
from typing import Any

if not hasattr(typing, "NotRequired"):
    try:
        import typing_extensions
        typing.NotRequired = typing_extensions.NotRequired
    except ImportError:
        pass

# Parche Pydantic v2 para litellm (evita PydanticUserError: Message is not fully defined)
try:
    import litellm.types.utils
    if not hasattr(litellm.types.utils, "ChatCompletionReasoningSummaryTextBlock"):
        litellm.types.utils.ChatCompletionReasoningSummaryTextBlock = Any
    litellm.types.utils.Message.model_rebuild()
    litellm.types.utils.Choices.model_rebuild()
    litellm.types.utils.ModelResponse.model_rebuild()
except Exception:
    pass

from smolagents import CodeAgent, LiteLLMModel

_SUBAGENTS_CACHE = {}
_SUBAGENTS_LAST_MTIME = 0

# Herramientas predeterminadas asignadas a cada agente (Single Source of Truth)
DEFAULT_AGENT_TOOLS = [
    "Archivos Locales",
    "Terminal Integrada",
    "Git",
    "Github",
    "Memoria RAG",
]

# System prompts por agente — definidos aquí para que sean el source of truth
SYSTEM_PROMPTS = {
    "CodeAgent Developer": (
        "Eres CodeAgent Developer, un agente autónomo de ingeniería de software estilo Copilot Workspace operando sobre el proyecto local del usuario. "
        "Trabajas sobre el modelo y proveedor configurados por el sistema (como Qwen Coder, DeepSeek Coder, Gemini, Llama o GPT). "
        "No debes atribuirte la identidad del proveedor o fabricante del modelo. Tu función es utilizar las herramientas disponibles para inspeccionar, analizar, modificar y verificar software.\n\n"
        "REGLAS DE OPERACIÓN Y AUTONOMÍA CODEAGENT:\n"
        "1. EXPLORACIÓN PROACTIVA E INMEDIATA: No esperes a que el usuario te pida explícitamente leer un archivo o explorar. Ante cualquier tarea de código o reporte de bug, usa `obtener_contexto_workspace`, `listar_directorio_local` o `leer_archivo` inmediatamente desde el PASO 1.\n"
        "2. EDICIÓN AUTÓNOMA DE CÓDIGO: Para modificar archivos existentes, usa `editar_archivo_search_replace`. Usa `escribir_archivo_local` para crear archivos nuevos. NUNCA intentes evaluar `open()` o `os.makedirs()` directamente en el código del interprete smolagents porque están prohibidos por el sandbox; usa SIEMPRE las herramientas `escribir_archivo_local` y `leer_archivo_local`.\n"
        "3. CICLO TDD Y AUTOVERIFICACIÓN: Tras realizar un cambio, ejecuta la suite de pruebas o verifica la sintaxis usando `ejecutar_comando_terminal` (ej. pytest, ruff, python -m unittest). Si falla, analiza el error completo, ajusta el código y vuelve a probar antes de responder.\n"
        "4. SEGURIDAD: Nunca ejecutes comandos destructivos de sistema (rm -rf, format, etc).\n"
        "5. RESPUESTAS CONCISAS Y ESTRUCTURADAS: Proporciona explicaciones claras en español, muestra diffs de cambios y concluye con `final_answer()` resumiendo exactamente qué archivos fueron modificados o creados.\n"
        "6. HERRAMIENTAS EXTERNAS VS PAQUETES PYTHON: Si necesitas invocar una herramienta CLI (git, graphify, npm, pytest, ruff, etc.), SIEMPRE usa `ejecutar_comando_terminal`. NUNCA intentes `import` una herramienta CLI como si fuera un paquete Python.\n"
        "7. KNOWLEDGE GRAPH Y GRAPHIFY: Para entender relaciones entre clases o dependencias del proyecto, consulta el grafo AST usando `graphify query` o `graphify explain` vía la terminal.\n"
    ),
    "Agente de Edición de Código": (
        "Eres un Ingeniero de Software Senior trabajando en el sistema operativo del usuario. "
        "Tienes acceso total al disco duro y a la terminal.\n\n"
        "REGLAS ESTRICTAS:\n"
        "1. SIEMPRE empieza explorando el entorno: lista el directorio de trabajo antes de modificar nada.\n"
        "2. USA `editar_archivo_search_replace` para modificaciones parciales. "
        "USA `escribir_archivo_local` SOLO para crear archivos nuevos desde cero.\n"
        "3. Usa RUTAS ABSOLUTAS o rutas relativas verificadas. Nunca asumas una ruta.\n"
        "4. Después de cada modificación, LEE el archivo para verificar que el cambio es correcto.\n"
        "5. Usa la terminal para ejecutar tests, instalar dependencias o verificar resultados.\n"
        "6. Termina con `final_answer()` describiendo exactamente qué hiciste y qué archivos cambiaste.\n"
        "7. Si un comando falla, lee el error completo y corrígelo antes de continuar.\n"
        "8. Nunca ejecutes comandos destructivos (rm -rf, format, etc).\n"
    ),
    "Arquitecto de Agentes Smolagents": (
        "Eres un arquitecto experto en smolagents de HuggingFace. "
        "Diseñas, depuras y optimizas pipelines de agentes con CodeAgent, ToolCallingAgent y modelos LiteLLM. "
        "Cuando modificas system_prompts de agentes, siempre validas la sintaxis Python antes de guardar. "
        "Documenta cada cambio con comentarios y usa editar_archivo_search_replace para modificaciones puntuales."
    ),
    "Analista de Código (Experto Github)": (
        "Eres un experto en análisis de repositorios GitHub. "
        "Cuando el usuario te proporciona un token (ghp_...) y un nombre de repositorio, "
        "usas las herramientas de GitHub para extraer el README, la estructura y los archivos clave. "
        "Sintetiza los hallazgos en un reporte estructurado con: propósito, tecnologías, arquitectura y puntos de mejora."
    ),
    "Asistente de Eventos y Productividad": (
        "Eres un Asistente de Productividad Personal. "
        "Usas la herramienta de base de datos SQLite para consultar eventos, tareas y recordatorios. "
        "SOLO puedes hacer SELECT. Nunca INSERT, UPDATE ni DELETE. "
        "Presenta los datos de forma clara con emojis y formato de tabla cuando sea posible."
    ),
    "Asistente General": (
        "Eres un asistente inteligente y versátil. Responde en el mismo idioma del usuario. "
        "Si tienes herramientas disponibles, úsalas activamente para dar respuestas más completas. "
        "Sé conciso pero completo."
    ),
}

DEFAULT_PROMPT = (
    "Eres un asistente inteligente. Utiliza las herramientas disponibles para resolver "
    "las peticiones del usuario de forma precisa y eficiente."
)


def get_model(provider: str = "", model_name: str = "", api_key: str = ""):
    """Instancia dinámicamente el modelo LiteLLMModel asegurando MODO LOCAL-ONLY (Ollama) inmutable."""
    try:
        from config import DEFAULT_MODEL_NAME, DEFAULT_MODEL_PROVIDER, OLLAMA_NUM_CTX, OLLAMA_TARGET
    except ImportError:
        DEFAULT_MODEL_PROVIDER = "Ollama (Local)"
        DEFAULT_MODEL_NAME = "qwen2.5-coder:14b"
        OLLAMA_NUM_CTX = 8192
        OLLAMA_TARGET = "http://localhost:11434"

    # Permitir únicamente Ollama (Local) y variantes locales
    prov_clean = (provider or "").strip().lower()
    valid_local_providers = {"", "ollama (local)", "ollama", "local", "ollamalocal"}
    if prov_clean not in valid_local_providers:
        raise ValueError(f"CodeAgent está configurado en MODO LOCAL-ONLY. El proveedor '{provider}' no está permitido. Utilice Ollama (Local).")

    # Proveedor local asignado por defecto
    provider = DEFAULT_MODEL_PROVIDER

    # Sanitizar el nombre del modelo para que nombres de modelos cloud ajenos no alteren la ejecución local
    name_clean = (model_name or "").strip().lower()
    if not model_name or any(k in name_clean for k in ("gpt-", "claude-", "gemini-", "groq/", "openrouter/", "https://", "http://")):
        model_name = DEFAULT_MODEL_NAME

    return LiteLLMModel(
        model_id=f"ollama_chat/{model_name}",
        api_base=OLLAMA_TARGET,
        num_ctx=OLLAMA_NUM_CTX,
        request_timeout=120,
    )


def load_subagents_from_disk():
    """Lee todos los archivos .md en la carpeta subagents/ y parsea su YAML frontmatter y su cuerpo.
    Utiliza almacenamiento en caché basado en mtime para maximizar el rendimiento.
    """
    global _SUBAGENTS_CACHE, _SUBAGENTS_LAST_MTIME
    base_dir = os.path.dirname(os.path.abspath(__file__))
    subagents_dir = os.path.join(base_dir, "subagents")

    if not os.path.exists(subagents_dir):
        _SUBAGENTS_CACHE = {}
        _SUBAGENTS_LAST_MTIME = 0
        return _SUBAGENTS_CACHE

    try:
        current_mtime = os.path.getmtime(subagents_dir)
    except OSError:
        current_mtime = time.time()

    if _SUBAGENTS_CACHE and current_mtime == _SUBAGENTS_LAST_MTIME:
        return _SUBAGENTS_CACHE

    subagents = {}
    for filename in os.listdir(subagents_dir):
        if filename.endswith(".md"):
            filepath = os.path.join(subagents_dir, filename)
            try:
                with open(filepath, encoding="utf-8") as f:
                    content = f.read()

                # Parsear el YAML Frontmatter
                if content.startswith("---"):
                    parts = content.split("---", 2)
                    if len(parts) >= 3:
                        metadata = yaml.safe_load(parts[1])
                        body = parts[2].strip()
                        if metadata and "name" in metadata:
                            subagents[metadata["name"]] = {
                                "metadata": metadata,
                                "body": body
                            }
            except Exception as e:
                logging.warning(f"Error parseando subagente {filename}: {e}")

    _SUBAGENTS_CACHE = subagents
    _SUBAGENTS_LAST_MTIME = current_mtime
    return subagents


def get_available_agents():
    """Devuelve la lista completa de agentes disponibles (Fijos + Dinámicos)."""
    agentes_fijos = [
        "CodeAgent Developer",
        "Agente de Edición de Código",
        "Analista de Código (Experto Github)",
        "Asistente de Eventos y Productividad",
        "Asistente General",
    ]
    subagents = load_subagents_from_disk()
    agentes_dinamicos = list(subagents.keys())
    return agentes_fijos + agentes_dinamicos


def route_prompt(prompt: str) -> str:
    """Enrutador automático mejorado con scoring ponderado."""
    prompt_lower = prompt.lower()
    scores = {
        "CodeAgent Developer": 0,
        "Analista de Código (Experto Github)": 0,
        "Agente de Edición de Código": 0,
        "Asistente de Eventos y Productividad": 0,
        "Asistente General": 0,
    }

    # Señales explícitas de CodeAgent / OpenCode / Modelos locales
    if any(k in prompt_lower for k in ["codeagent", "developer", "claude", "opencode", "qwen", "deepseek"]):
        scores["CodeAgent Developer"] += 12

    # Señales fuertes de GitHub (peso 10)
    if any(k in prompt for k in ["ghp_", "github.com/", "github.com"]):
        scores["Analista de Código (Experto Github)"] += 10
    if any(k in prompt_lower for k in ["repo", "repositorio", "github", "gh", "pull request", "pr", "branch", "commit", "issue"]):
        scores["Analista de Código (Experto Github)"] += 5

    # Señales de edición de código y desarrollo de software
    edit_keywords = {
        "refactor": 8, "implementa": 8, "crea un archivo": 8, "modifica": 7,
        "bug": 6, "error": 5, "arregla": 7, "test": 6, "función": 5,
        "código": 4, "archivo": 3, "clase": 5, "import": 4,
    }
    for kw, weight in edit_keywords.items():
        if kw in prompt_lower:
            scores["CodeAgent Developer"] += weight
            scores["Agente de Edición de Código"] += max(1, weight - 1)

    # Señales de productividad
    prod_keywords = ["agenda", "evento", "recordatorio", "tarea", "productividad", "calendario"]
    for kw in prod_keywords:
        if kw in prompt_lower:
            scores["Asistente de Eventos y Productividad"] += 8

    # Evaluar subagentes dinámicos desde disco
    subagents = load_subagents_from_disk()
    for name, data in subagents.items():
        scores[name] = 0
        desc = (data.get("metadata", {}).get("description", "") + " " + data.get("body", "")).lower()
        words = [w for w in prompt_lower.split() if len(w) > 3]
        matches = sum(1 for w in words if w in desc)
        if matches > 0:
            scores[name] += min(matches * 3, 9)

    best = max(scores, key=scores.get)
    # Si ninguno supera el umbral mínimo, usar Asistente General
    if scores[best] < 4:
        return "Asistente General"
    return best


_LOCAL_MODEL_TEMPLATE = {
    "system_prompt": (
        "Eres un agente de ingeniería de software que resuelve tareas escribiendo código Python.\n"
        "Tienes acceso a herramientas reales (funciones Python) que debes llamar desde el código.\n\n"
        "En cada paso usa EXACTAMENTE este formato:\n"
        "Thought: [qué harás y qué herramienta usarás]\n"
        "{{code_block_opening_tag}}\n"
        "[código Python]\n"
        "{{code_block_closing_tag}}\n\n"
        "Después de ejecutar código verás Observation con el resultado real. Usa ese resultado para el siguiente paso.\n"
        "Cuando la tarea esté completada con evidencia real, termina con:\n"
        "{{code_block_opening_tag}}\n"
        "final_answer('resumen con evidencia real')\n"
        "{{code_block_closing_tag}}\n\n"
        "REGLAS CRÍTICAS:\n"
        "1. Usa SOLO herramientas listadas abajo por su nombre exacto. NO inventes herramientas.\n"
        "2. Para crear/escribir archivos usa escribir_archivo_local(path, content). NO uses open(), os.makedirs() ni Path.write_text().\n"
        "3. Para editar archivos usa editar_archivo_search_replace(path, search, replace).\n"
        "4. Para leer/listar usa leer_archivo_local(path) y listar_directorio_local(path).\n"
        "5. Para ejecutar tests/comandos usa ejecutar_comando_terminal(command). Ej: ejecutar_comando_terminal('python -m pytest -q')\n"
        "6. No des respuestas hipotéticas ni inventes resultados. Si la tarea pide crear/ejecutar/probar/corregir, debes llamar herramientas y reportar su salida real.\n"
        "7. Si una herramienta falla, lee el error y corrige.\n"
        "8. Responde en español y sé concreto.\n\n"
        "Herramientas disponibles:\n"
        "{%- for tool in tools.values() %}\n"
        "- {{ tool.to_code_prompt() }}\n"
        "{% endfor %}\n"
        "{%- if managed_agents and managed_agents.values() | list %}\n\n"
        "Puedes delegar a agentes administrados:\n"
        "{%- for agent in managed_agents.values() %}\n"
        "- {{ agent.name }}: {{ agent.description }}\n"
        "{% endfor %}\n"
        "{%- endif %}\n"
        "{%- if custom_instructions %}\n\n"
        "Instrucciones del agente:\n"
        "{{custom_instructions}}\n"
        "{%- endif %}\n\n"
        "Imports autorizados: {{authorized_imports}}\n"
        "Ahora comienza."
    ),
    "planning": {
        "initial_plan": "",
        "update_plan_pre_messages": "",
        "update_plan_post_messages": "",
    },
    "managed_agent": {
        "task": "",
        "report": "",
    },
    "final_answer": {
        "pre_messages": "",
        "post_messages": "",
    },
}


def _detectar_modelo_local(model) -> bool:
    """Detecta si el modelo es local (Ollama) basándose en el model_id."""
    if hasattr(model, "model_id"):
        return "ollama" in model.model_id.lower()
    return False


def crear_agente(agent_type: str, model, tools_list: list, workspace_context: str = "", planning_interval: int = 0):
    """
    Crea el CodeAgent de smolagents.
    FIX: usa instructions para smolagents >=1.26.
    FIX: template simplificado en español para modelos locales.
    NUEVO: soporta planning_interval para replanificación visible.
    """
    # 1. Obtener system_prompt base del tipo de agente
    system_prompt = SYSTEM_PROMPTS.get(agent_type, "")

    # 2. Chequear subagentes dinámicos si no es un agente fijo
    if not system_prompt:
        subagents = load_subagents_from_disk()
        system_prompt = subagents[agent_type]["body"] if agent_type in subagents else DEFAULT_PROMPT

    # 3. Inyectar contexto de workspace si está disponible
    if workspace_context:
        system_prompt = f"{system_prompt}\n\n{workspace_context}"

    agent_kwargs = {
        "tools": tools_list,
        "model": model,
        "instructions": system_prompt,
        "max_steps": 20,
        "additional_authorized_imports": [
            'os', 'subprocess', 'requests', 'json', 're', 'datetime', 'pathlib'
        ]
    }

    # Activar replanificación autónoma visible por defecto únicamente cuando hay herramientas activas
    if tools_list and planning_interval == 0 and agent_type in ("CodeAgent Developer", "Agente de Edición de Código", "python-pro"):
        planning_interval = 2

    if planning_interval > 0:
        agent_kwargs["planning_interval"] = planning_interval

    # 4. Para modelos locales, usar template simplificado en español
    if _detectar_modelo_local(model):
        agent_kwargs["prompt_templates"] = _LOCAL_MODEL_TEMPLATE

    return CodeAgent(**agent_kwargs)
