# CodeAgent

Entorno local para ejecutar y supervisar agentes de IA sobre repositorios de codigo. Permite planificar, explorar, editar y verificar tareas usando modelos locales (Ollama) o proveedores en la nube a traves de LiteLLM, evitando que los modelos dependan solo de llamadas manuales y scripts sueltos.

## Arquitectura

```text
Frontend (React + Vite en frontend/dist)
                │
                ▼
Servidor local HTTP / Proxy Ollama (mis_agentes_inteligentes/localcode_server.py)
                │
                ▼
Pipeline de agentes (mis_agentes_inteligentes/agent_pipeline.py)
  PLAN ─► EXPLORE ─► EXECUTE ─► VERIFY ─► CRITIC ─► DONE
                         ▲                 │ (error / fallo)
                         └───── REPLAN ◄───┘
                │
                ├── Contexto AST (mis_agentes_inteligentes/graph_context.py + graphify-out/)
                ├── Contratos de tarea (sdd_contract/task_contract.py)
                └── Subagentes Markdown (mis_agentes_inteligentes/subagents/)
```

## Funcionalidades implementadas

- **Pipeline por fases con niveles de ejecucion:** `agent_pipeline.py` define cuatro niveles adaptativos (chat directo, accion rapida, feature estandar y ciclo completo con critica y replanificacion).
- **Contratos de tarea (`sdd_contract/`):** Wrappers sobre `ChatTaskContract`, `ActionTaskContract`, `FeatureTaskContract` y `RecoveryTaskContract` para controlar que fases y herramientas estan permitidas.
- **Servidor local y proxy a Ollama:** `localcode_server.py` sirve `frontend/dist/index.html` y actua como proxy hacia `http://localhost:11434`, con configuracion por variables de entorno (`CODEAGENT_PORT`, `CODEAGENT_AUTH_TOKEN`, `CODEAGENT_INSTANCE_ID`).
- **Contexto por grafo AST (`graph_context.py`):** Lee `graphify-out/graph.json` y mantiene una cache en memoria invalidada por `mtime`.
- **Subagentes en Markdown:** En `mis_agentes_inteligentes/subagents/` existen cuatro definiciones: `code-reviewer.md`, `frontend-developer.md`, `python-pro.md` y `security-auditor.md`.
- **Verificacion estructural SDD:** `scripts/sdd_check.py` comprueba trazabilidad entre especificaciones, codigo, pruebas y evidencia (`INV-001` a `INV-008` y `SPEC-009` a `SPEC-014`).

## Stack principal

- **Backend y agentes:** Python 3.11+, `smolagents`, `litellm`, `openai`, `langchain-*`, `chromadb`, `sentence-transformers`.
- **Frontend:** React 19, TypeScript, Vite 8 (`frontend/`).
- **Runner de escritorio:** `desktop_app.py` (requiere `pywebview`, no incluido actualmente en `requirements.txt`).
- **Calidad y verificacion:** `ruff`, `mypy` (`pyproject.toml`), `pytest`, `scripts/sdd_check.py`.

## Instalacion y uso

1. Crear y activar un entorno virtual en la raiz del repositorio:

```bash
python -m venv .venv
# Windows (PowerShell)
.venv\Scripts\Activate.ps1
# Linux / macOS
source .venv/bin/activate
```

2. Instalar las dependencias de Python. El archivo esta en `mis_agentes_inteligentes/requirements.txt` (no en la raiz):

```bash
pip install -r mis_agentes_inteligentes/requirements.txt
```

3. Verificar la trazabilidad estructural SDD (comprobado en este entorno con Python 3.11.15, resultado `PASS`):

```bash
python scripts/sdd_check.py
```

4. Iniciar el servidor local (sirve `frontend/dist/` en el puerto `8000` por defecto y hace proxy a Ollama en `http://localhost:11434`):

```bash
python -m mis_agentes_inteligentes.localcode_server
```

5. Frontend (opcional si deseas reconstruirlo, `frontend/dist/index.html` ya existe en el repo):

```bash
cd frontend
npm install
npm run build
```

## Estado actual y limitaciones

- **Dependencia de escritorio (`pywebview`):** Ya esta declarada en `mis_agentes_inteligentes/requirements.txt` (y se elimino la entrada duplicada de `openai`), pero en el entorno `.venv` verificado aqui aun no estaba instalada (`pip install -r mis_agentes_inteligentes/requirements.txt`).
- **Lanzadores `.bat` ausentes:** Documentacion anterior mencionaba `Lanzar_CodeAgent_Desktop.bat` e `Iniciar_OpenCode.bat`, pero no existen en la raiz del repositorio; usa los comandos manuales indicados arriba.
- **Version unificada:** `mis_agentes_inteligentes/version.py` (`5.0.0`) es la fuente unica de version; `agent_pipeline.py` ahora importa `CODEAGENT_VERSION` desde alli y se limpio la referencia antigua en `desktop_app.py`.
- **Raiz con multiples informes historicos:** Los informes de auditorias y migraciones permanecen en la raiz y estan indexados en [docs/AUDITORIAS_Y_MIGRACIONES.md](docs/AUDITORIAS_Y_MIGRACIONES.md).
- **Ejecucion de la suite `pytest`:** No se ejecuto en esta actualizacion, por lo que no se informa una cifra de pruebas aprobadas aqui.
