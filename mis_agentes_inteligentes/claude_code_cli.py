#!/usr/bin/env python3
"""
Claude Code Local CLI (OpenCode)
Interfaz de terminal para interactuar con agentes locales estilo Claude Code
conectados a modelos Ollama (qwen2.5-coder, deepseek-coder) o proveedores Cloud.
"""
import argparse
import contextlib
import os
import sys
import time
import uuid
from pathlib import Path

# Asegurar importación de módulos locales y del paquete padre.
_PACKAGE_DIR = os.path.dirname(os.path.abspath(__file__))
_REPO_ROOT = os.path.dirname(_PACKAGE_DIR)
for _path in (_PACKAGE_DIR, _REPO_ROOT):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from main import ejecutar_agentes  # noqa: E402
from runtime.runtime import get_runtime  # noqa: E402
from tools import set_active_workspace  # noqa: E402

try:
    from dotenv import load_dotenv
    load_dotenv(os.path.join(os.path.dirname(os.path.abspath(__file__)), ".env"))
except ImportError:
    pass

# Intento de formato enriquecido de consola con rich
try:
    from rich.console import Console
    from rich.markdown import Markdown
    from rich.panel import Panel
    console = Console(legacy_windows=False, safe_box=True)
    HAS_RICH = True
except ImportError:
    console = None
    HAS_RICH = False


TERMINAL_STATUSES = frozenset({"COMPLETED", "FAILED", "BLOCKED", "CANCELLED"})
EXIT_COMPLETED = 0
EXIT_FAILED = 1
EXIT_INVALID = 2
EXIT_BLOCKED = 3
EXIT_CANCELLED = 4
EXIT_INTERRUPTED = 130
DEFAULT_TOOLS = ["Archivos Locales", "Terminal Integrada", "Git", "Github"]


class WorkspaceValidationError(ValueError):
    pass


def _configure_output() -> None:
    for stream in (sys.stdout, sys.stderr):
        reconfigure = getattr(stream, "reconfigure", None)
        if reconfigure is None:
            continue
        with contextlib.suppress(AttributeError, OSError, ValueError):
            reconfigure(encoding="utf-8", errors="replace")


def _output_supports_unicode() -> bool:
    encoding = getattr(sys.stdout, "encoding", None) or "utf-8"
    try:
        "✓│┌".encode(encoding)
        return True
    except (LookupError, UnicodeEncodeError):
        return False


def _ascii_safe(text: str) -> str:
    encoding = getattr(sys.stdout, "encoding", None) or "utf-8"
    try:
        return text.encode(encoding, errors="replace").decode(encoding, errors="replace")
    except (LookupError, UnicodeEncodeError):
        return text.encode("ascii", errors="replace").decode("ascii")


def _print(text: str = "") -> None:
    try:
        print(text)
    except UnicodeEncodeError:
        print(_ascii_safe(str(text)))


def _print_markdown(text: str) -> None:
    text = str(text)
    if HAS_RICH and _output_supports_unicode():
        try:
            console.print(Markdown(f"\n{text}\n"))
            return
        except UnicodeEncodeError:
            pass
    _print(text)


def validate_workspace(value: str | None) -> Path:
    if not value or not str(value).strip():
        raise WorkspaceValidationError("Workspace is required. Use --workspace PATH.")

    try:
        resolved = Path(value).expanduser().resolve(strict=True)
    except (OSError, RuntimeError) as exc:
        raise WorkspaceValidationError(f"Workspace is not accessible: {value} ({exc})") from exc

    if not resolved.is_dir():
        raise WorkspaceValidationError(f"Workspace is not a directory: {resolved}")
    if not os.access(resolved, os.R_OK | os.W_OK | os.X_OK):
        raise WorkspaceValidationError(f"Workspace is not accessible: {resolved}")

    package_root = Path(__file__).resolve().parent
    installation_root = package_root.parent
    if (
        resolved in (installation_root, package_root)
        or installation_root in resolved.parents
        or package_root in resolved.parents
    ):
        raise WorkspaceValidationError(
            "Workspace resolves to the executing CodeAgent installation; choose an external workspace."
        )

    return resolved


def print_banner() -> None:
    title = "💻 CodeAgent Local CLI" if _output_supports_unicode() else "CodeAgent Local CLI"
    sub = "Conectado a Ollama (Qwen 2.5 Coder / DeepSeek Coder) y smolagents"
    if HAS_RICH and _output_supports_unicode():
        console.print(Panel.fit(f"[bold cyan]{title}[/bold cyan]\n[dim]{sub}[/dim]", border_style="cyan"))
    else:
        _print("=" * 60)
        _print(title)
        _print(sub)
        _print("=" * 60)


def exit_code_for_status(status: str | None) -> int:
    return {
        "COMPLETED": EXIT_COMPLETED,
        "FAILED": EXIT_FAILED,
        "BLOCKED": EXIT_BLOCKED,
        "CANCELLED": EXIT_CANCELLED,
    }.get(status or "", EXIT_FAILED)


def wait_for_terminal(runtime, task_id: str, timeout: float | None = None) -> dict:
    started = time.monotonic()
    last_state = None
    while True:
        task = runtime.get_task(task_id)
        if task is None:
            raise RuntimeError(f"Task disappeared from canonical persistence: {task_id}")

        state = task.get("current_state")
        if state != last_state:
            _print(f"Estado: {state or 'DESCONOCIDO'} | Status: {task.get('status')}")
            last_state = state

        if task.get("status") in TERMINAL_STATUSES:
            return task
        if timeout is not None and time.monotonic() - started >= timeout:
            raise TimeoutError(f"Timed out waiting for task {task_id}")
        time.sleep(0.25)


def _print_task_result(runtime, task: dict) -> None:
    task_id = task.get("id")
    _print(f"Task ID: {task_id}")
    if task.get("attempt_id"):
        _print(f"Attempt ID: {task['attempt_id']}")
    _print(f"Status final: {task.get('status')}")
    if task.get("block_code"):
        _print(f"Block code: {task.get('block_code')}")
        if task.get("block_description"):
            _print(f"Block description: {task.get('block_description')}")

    events = runtime.get_events(task_id)
    terminal = [
        event for event in events
        if event.get("event_type") in ("TASK_COMPLETED", "TASK_FAILED", "TASK_BLOCKED", "TASK_CANCELLED")
    ]
    if terminal:
        payload = terminal[-1].get("payload") or {}
        output = payload.get("output")
        if output:
            _print_markdown(output)


def execute_prompt(
    prompt: str,
    runtime,
    workspace: Path,
    provider: str,
    model_name: str,
    agent_type: str,
    selected_tools: list[str],
) -> int:
    runner, _metricas = ejecutar_agentes(
        user_prompt=prompt,
        provider=provider,
        model_name=model_name,
        api_key="",
        agent_type=agent_type,
        selected_tools=selected_tools,
        run_pipeline=False,
    )
    if not callable(runner):
        raise RuntimeError(f"No se pudo construir el agent runner: {runner}")

    task_id = str(uuid.uuid4())
    try:
        runtime.start_task(
            goal=prompt,
            project_path=str(workspace),
            agent_runner=runner,
            task_id=task_id,
        )
    except KeyboardInterrupt:
        runtime.cancel_task(task_id)
        _print("Cancelación solicitada; el estado canónico se está persistiendo.")
        try:
            cancelled = wait_for_terminal(runtime, task_id, timeout=10)
        except KeyboardInterrupt:
            return EXIT_INTERRUPTED
        except Exception as exc:
            _print(f"No se pudo confirmar la cancelación: {exc}")
            return EXIT_INTERRUPTED
        _print_task_result(runtime, cancelled)
        return EXIT_INTERRUPTED
    _print(f"Task ID: {task_id}")

    try:
        task = wait_for_terminal(runtime, task_id)
    except KeyboardInterrupt:
        runtime.cancel_task(task_id)
        _print("Cancelación solicitada; el estado canónico se está persistiendo.")
        try:
            cancelled = wait_for_terminal(runtime, task_id, timeout=10)
        except KeyboardInterrupt:
            return EXIT_INTERRUPTED
        except Exception as exc:
            _print(f"No se pudo confirmar la cancelación: {exc}")
            return EXIT_INTERRUPTED
        _print_task_result(runtime, cancelled)
        return EXIT_INTERRUPTED

    _print_task_result(runtime, task)
    return exit_code_for_status(task.get("status"))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="CodeAgent Local CLI")
    parser.add_argument("--workspace", required=True, help="Workspace externo para la tarea")
    parser.add_argument("--prompt", help="Ejecuta un único prompt y termina")
    parser.add_argument("--provider", default=os.getenv("DEFAULT_PROVIDER", "Ollama (Local)"))
    parser.add_argument("--model", default=os.getenv("DEFAULT_MODEL", "qwen2.5-coder:14b"))
    parser.add_argument("--agent-type", default="CodeAgent Developer")
    return parser


def _interactive_loop(
    runtime,
    workspace: Path,
    provider: str,
    model_name: str,
    agent_type: str,
    selected_tools: list[str],
) -> int:
    print_banner()
    _print(f"Agente activo: {agent_type}")
    _print(f"Modelo: {provider} / {model_name}")
    _print(f"Workspace: {workspace}")
    _print(f"Herramientas: {', '.join(selected_tools)}")
    _print("Escribe '/help' para ver comandos, '/exit' para salir.\n")

    while True:
        try:
            prompt = input("\n\033[1;32mcodeagent>\033[0m ").strip()
        except KeyboardInterrupt:
            _print("\nInterrumpido.")
            return EXIT_INTERRUPTED
        except EOFError:
            _print("\n¡Hasta luego!")
            return EXIT_COMPLETED

        if not prompt:
            continue

        cmd = prompt.lower()
        if cmd in ("/exit", "/quit"):
            _print("Cerrando sesión de Claude Code Local...")
            return EXIT_COMPLETED
        if cmd == "/help":
            help_text = (
                "**Comandos disponibles en Claude Code CLI:**\n"
                "- `/help` — Muestra esta ayuda\n"
                "- `/status` — Muestra la configuración del modelo y herramientas\n"
                "- `/model <nombre>` — Cambia el modelo (ej. /model deepseek-coder:6.7b)\n"
                "- `/explore` — Explora la estructura del proyecto actual\n"
                "- `/test` — Ejecuta la suite de pruebas unitarias del proyecto\n"
                "- `/diff` — Muestra los cambios no commiteados de Git\n"
                "- `/clear` — Limpia la consola\n"
                "- `/exit` — Sale del CLI\n"
                "- `/multiline` — Inicia captura de texto multilínea hasta `/end`\n"
            )
            _print_markdown(help_text)
            continue
        if cmd == "/clear":
            os.system("cls" if os.name == "nt" else "clear")
            print_banner()
            continue
        if cmd == "/status":
            _print(f"Directorio: {workspace}")
            _print(f"Agente: {agent_type}")
            _print(f"Proveedor: {provider} | Modelo: {model_name}")
            _print(f"Herramientas: {', '.join(selected_tools)}")
            continue
        if cmd.startswith("/model "):
            model_name = prompt.split(" ", 1)[1].strip()
            _print(f"Modelo actualizado a: {model_name}")
            continue
        if cmd == "/multiline":
            _print("\n📝 Iniciando captura de texto multilínea. Escribe tus líneas y termina con `/end`:")
            multiline_lines = []
            while True:
                try:
                    line = input("  ")
                except KeyboardInterrupt:
                    _print("\nCaptura multilinea cancelada.")
                    break
                except EOFError:
                    _print("\nFin de entrada.")
                    break
                if line.strip().lower() == "/end":
                    full_prompt = "\n".join(multiline_lines)
                    _print(f"\nCapturado {len(multiline_lines)} líneas. Ejecutando...\n")
                    try:
                        exit_code = execute_prompt(
                            prompt=full_prompt,
                            runtime=runtime,
                            workspace=workspace,
                            provider=provider,
                            model_name=model_name,
                            agent_type=agent_type,
                            selected_tools=selected_tools,
                        )
                    except Exception as exc:
                        _print(f"Error: {exc}")
                    break
                multiline_lines.append(line)
            continue
        if cmd == "/explore":
            prompt = "@workspace Explora la estructura de archivos y tecnologías del proyecto actual."
        elif cmd == "/test":
            prompt = (
                "Ejecuta los tests unitarios del proyecto usando "
                "ejecutar_comando_terminal y reporta los resultados."
            )
        elif cmd == "/diff":
            prompt = "Muestra el estado de git status y git diff de los archivos modificados."

        _print(f"Pensando con {model_name}...")
        try:
            exit_code = execute_prompt(
                prompt=prompt,
                runtime=runtime,
                workspace=workspace,
                provider=provider,
                model_name=model_name,
                agent_type=agent_type,
                selected_tools=selected_tools,
            )
        except Exception as exc:
            _print(f"Error: {exc}")
            continue
        if exit_code == EXIT_INTERRUPTED:
            return exit_code


def main(argv: list[str] | None = None) -> int:
    _configure_output()
    parser = build_parser()
    args = parser.parse_args(argv)

    try:
        workspace = validate_workspace(args.workspace)
    except WorkspaceValidationError as exc:
        _print(f"Error: {exc}")
        return EXIT_INVALID

    provider = args.provider
    model_name = args.model
    agent_type = args.agent_type
    selected_tools = list(DEFAULT_TOOLS)

    set_active_workspace(str(workspace))
    runtime = get_runtime()

    if args.prompt is not None:
        try:
            return execute_prompt(
                prompt=args.prompt,
                runtime=runtime,
                workspace=workspace,
                provider=provider,
                model_name=model_name,
                agent_type=agent_type,
                selected_tools=selected_tools,
            )
        except KeyboardInterrupt:
            return EXIT_INTERRUPTED
        except Exception as exc:
            _print(f"Error: {exc}")
            return EXIT_FAILED

    return _interactive_loop(
        runtime=runtime,
        workspace=workspace,
        provider=provider,
        model_name=model_name,
        agent_type=agent_type,
        selected_tools=selected_tools,
    )


if __name__ == "__main__":
    sys.exit(main())
