import logging
import os
import threading
import time
import uuid
from collections.abc import Callable
from typing import Any

from .event_bus import EventBus, get_event_bus

try:
    from storage.database import DatabaseManager, get_db_manager
except ImportError:
    from mis_agentes_inteligentes.storage.database import DatabaseManager, get_db_manager


class CodeAgentRuntime:
    """Motor de ejecución autónomo desacoplado para CodeAgent v6.1.
    Gestión semántica estricta de Pausa (PAUSED), Reanudación (RESUMING) y Cancelación (CANCELLED).
    """

    def __init__(self, db_manager: DatabaseManager | None = None, event_bus: EventBus | None = None):
        self.db = db_manager or get_db_manager()
        self.event_bus = event_bus or get_event_bus()
        self._active_threads: dict[str, threading.Thread] = {}
        self._pause_flags: dict[str, threading.Event] = {}
        self._cancel_flags: dict[str, threading.Event] = {}

    @staticmethod
    def _decide_terminal(metrics: Any) -> tuple[str, str, bool, dict[str, Any], dict[str, Any] | None]:
        """Fail-closed terminal decision based on the canonical verification authority."""
        if not isinstance(metrics, dict):
            metrics = {}
        verification = metrics.get("verification_results", {})
        if not isinstance(verification, dict):
            verification = {}

        authority = verification.get("authority")
        state = verification.get("state")
        if authority == "VerificationEngine":
            if state == "BLOCKED":
                block = {
                    "code": verification.get("block_code") or "UNKNOWN",
                    "description": verification.get("block_description") or "Task blocked by verification",
                    "evidence": verification.get("block_evidence") or {
                        "checks": [
                            c for c in verification.get("checks", [])
                            if isinstance(c, dict) and c.get("status") == "BLOCKED"
                        ]
                    },
                }
                return "BLOCKED", "TASK_BLOCKED", False, verification, block
            # Only mark COMPLETED when either:
            # 1. Explicit PASS with success=True (verification ran and passed)
            # 2. NOT_REQUIRED AND success=True AND there's evidence of actual execution
            if state == "PASS" and verification.get("success") is True:
                return "COMPLETED", "TASK_COMPLETED", True, verification, None
            # NOT_REQUIRED state alone is NOT sufficient for COMPLETED
            # It indicates verification was skipped, but we need execution evidence
            if state == "NOT_REQUIRED":
                # Check if there's evidence of actual execution (tool calls, program output, etc.)
                exec_count = metrics.get("execution_count", 0) or 0
                tool_calls = metrics.get("tool_calls_count", 0) or 0
                if verification.get("success") is True and (metrics.get("runner_completed") is True or exec_count > 0 or tool_calls > 0):
                    return "COMPLETED", "TASK_COMPLETED", True, verification, None
                # Without execution evidence, task is not truly completed
                return "FAILED", "TASK_FAILED", False, {"success": False, "state": "NOT_REQUIRED", "evidence": "No execution evidence"}, None

        failed = dict(verification) if verification else {"success": False}
        failed.setdefault("success", False)
        failed.setdefault("state", "FAIL")
        return "FAILED", "TASK_FAILED", False, failed, None

    @staticmethod
    def _classify_infrastructure_block(exc: Exception) -> dict[str, Any] | None:
        message = str(exc).lower()
        rules = (
            (("ollama", "model not found", "model unavailable", "connection refused"), "LOCAL_MODEL_UNAVAILABLE"),
            (("permission denied", "access is denied", "requires permission"), "PERMISSION_REQUIRED"),
            (("no such file or directory", "missing dependency", "not installed"), "MISSING_DEPENDENCY"),
            (("connection timed out", "temporary failure in name resolution", "unreachable"), "EXTERNAL_DEPENDENCY_UNREACHABLE"),
        )
        for needles, code in rules:
            if any(needle in message for needle in needles):
                return {
                    "code": code,
                    "description": str(exc),
                    "evidence": {"exception_type": type(exc).__name__, "message": str(exc)},
                }
        return None

    def start_task(self, goal: str, project_path: str = ".", agent_runner: Callable[[str], str] | None = None, task_id: str | None = None) -> str:
        """Inicia una nueva tarea agéntica de forma asíncrona y la registra en SQLite."""
        task_id = task_id or str(uuid.uuid4())
        abs_project = os.path.abspath(project_path)

        from agent_pipeline import AgentStateMachineController

        controller = AgentStateMachineController(workspace_dir=abs_project)
        level = controller.infer_execution_level(goal)

        self.db.create_task(task_id, abs_project, goal, level.value)
        self.event_bus.publish(task_id, "TASK_CREATED", {
            "task_id": task_id,
            "goal": goal,
            "project_path": abs_project,
            "execution_level": level.value
        })

        pause_event = threading.Event()
        cancel_event = threading.Event()
        self._pause_flags[task_id] = pause_event
        self._cancel_flags[task_id] = cancel_event

        attempt_id = str(uuid.uuid4())
        if not self.db.claim_task_attempt(task_id, attempt_id, ("CREATED", "PENDING")):
            raise RuntimeError(f"Could not claim new task attempt: {task_id}")
        thread = threading.Thread(
            target=self._run_task_worker,
            args=(task_id, attempt_id, goal, abs_project, level, agent_runner, pause_event, cancel_event),
            daemon=True,
            name=f"CodeAgentWorker-{task_id[:8]}"
        )
        self._active_threads[task_id] = thread
        thread.start()

        return task_id

    def _run_task_worker(
        self,
        task_id: str,
        attempt_id: str,
        goal: str,
        project_path: str,
        level: Any,
        agent_runner: Callable[[str], str] | None,
        pause_event: threading.Event,
        cancel_event: threading.Event
    ) -> None:
        if cancel_event.is_set():
            changed = self.db.update_task_status(
                task_id, "CANCELLED", current_state="DONE",
                expected_attempt_id=attempt_id,
            )
            if changed:
                self.event_bus.publish(task_id, "TASK_CANCELLED", {"task_id": task_id})
            return

        self.event_bus.publish(task_id, "STATE_CHANGED", {"state": "PLAN", "status": "RUNNING"})

        try:
            from agent_pipeline import AgentStateMachineController

            controller = AgentStateMachineController(workspace_dir=project_path, db_manager=self.db, event_bus=self.event_bus)

            def event_aware_runner(prompt: str) -> str:
                if cancel_event.is_set():
                    raise InterruptedError("CANCELLED")
                if pause_event.is_set():
                    raise InterruptedError("PAUSED")
                t_start = time.time()
                self.event_bus.publish(task_id, "LLM_CALL_STARTED", {
                    "prompt_snippet": prompt[:100],
                    "timestamp": t_start
                })

                res = ""
                if agent_runner:
                    res = agent_runner(prompt)
                else:
                    try:
                        from tools import agente_desarrollador_codeagent
                        res = str(agente_desarrollador_codeagent.run(prompt))
                    except Exception:
                        raise  # Propagate exceptions to runtime for proper classification

                t_end = time.time()
                self.event_bus.publish(task_id, "LLM_CALL_COMPLETED", {
                    "duration": round(t_end - t_start, 2),
                    "timestamp": t_end
                })
                if cancel_event.is_set():
                    raise InterruptedError("CANCELLED")
                if pause_event.is_set():
                    raise InterruptedError("PAUSED")
                return res

            try:
                output_text, metrics = controller.run(
                    user_goal=goal,
                    agent_runner=event_aware_runner,
                    level=level,
                    session_id=task_id,
                    cancel_event=cancel_event,
                    pause_event=pause_event,
                    attempt_id=attempt_id,
                )
            except InterruptedError as ie:
                if str(ie) == "CANCELLED" or cancel_event.is_set():
                    changed = self.db.update_task_status(
                        task_id, "CANCELLED", current_state="DONE",
                        expected_attempt_id=attempt_id,
                    )
                    if changed:
                        self.event_bus.publish(task_id, "TASK_CANCELLED", {"task_id": task_id})
                    return
                if str(ie) == "PAUSED" or pause_event.is_set():
                    last_chk = self.db.get_latest_checkpoint(task_id)
                    current_st = last_chk.get("state", "EXECUTE") if last_chk else "EXECUTE"
                    changed = self.db.update_task_status(
                        task_id, "PAUSED", current_state=current_st,
                        expected_attempt_id=attempt_id,
                    )
                    if changed:
                        self.event_bus.publish(task_id, "TASK_PAUSED", {"task_id": task_id, "state": current_st})
                    return
                raise

            # Verificar cancelación activa tras ejecución
            if cancel_event.is_set():
                self.db.update_task_status(task_id, "CANCELLED", current_state="DONE", expected_attempt_id=attempt_id)
                self.event_bus.publish(task_id, "TASK_CANCELLED", {"task_id": task_id})
                return

            # Verificar pausa activa tras ejecución
            if pause_event.is_set():
                last_chk = self.db.get_latest_checkpoint(task_id)
                current_st = last_chk.get("state", "EXECUTE") if last_chk else "EXECUTE"
                self.db.update_task_status(task_id, "PAUSED", current_state=current_st, expected_attempt_id=attempt_id)
                self.event_bus.publish(task_id, "TASK_PAUSED", {"task_id": task_id, "state": current_st})
                return

            # Brief finalization grace window: late pause/cancel intent must win
            # over a terminal commit for very fast tasks.
            grace_deadline = time.time() + 0.2
            while time.time() < grace_deadline:
                if cancel_event.is_set() or pause_event.is_set():
                    break
                time.sleep(0.01)

            # Terminal decision: verification is the canonical completion authority.
            terminal_status, terminal_event, verifier_passed, verification_results, block_info = (
                self._decide_terminal(metrics)
            )

            # Do not overwrite an explicit cancel/pause terminal intent.
            if cancel_event.is_set():
                self.db.update_task_status(task_id, "CANCELLED", current_state="DONE", expected_attempt_id=attempt_id)
                self.event_bus.publish(task_id, "TASK_CANCELLED", {"task_id": task_id})
                return
            if pause_event.is_set():
                last_chk = self.db.get_latest_checkpoint(task_id)
                current_st = last_chk.get("state", "EXECUTE") if last_chk else "EXECUTE"
                self.db.update_task_status(task_id, "PAUSED", current_state=current_st, expected_attempt_id=attempt_id)
                self.event_bus.publish(task_id, "TASK_PAUSED", {"task_id": task_id, "state": current_st})
                return

            updated = self.db.finalize_task_attempt(
                task_id=task_id, attempt_id=attempt_id, status=terminal_status,
                checkpoint_state="DONE" if terminal_status != "BLOCKED" else "BLOCKED",
                checkpoint_plan=output_text,
                failed_verification=None if verifier_passed else (verification_results or {"success": False}),
                replans_count=metrics.get("replans_count", 0) if isinstance(metrics, dict) else 0,
                event_type=terminal_event,
                event_payload={
                    "task_id": task_id,
                    "output": output_text,
                    "metrics": metrics,
                    "block": block_info,
                },
                block_info=block_info,
            )
            if not updated:
                latest = self.db.get_task(task_id)
                latest_status = (latest or {}).get("status")
                if latest_status == "CANCELLED":
                    self.event_bus.publish(task_id, "TASK_CANCELLED", {"task_id": task_id})
                elif latest_status == "PAUSED":
                    last_chk = self.db.get_latest_checkpoint(task_id)
                    current_st = last_chk.get("state", "EXECUTE") if last_chk else "EXECUTE"
                    self.event_bus.publish(task_id, "TASK_PAUSED", {"task_id": task_id, "state": current_st})
                return
            payload = {
                "task_id": task_id,
                "output": output_text,
                "metrics": metrics,
                "block": block_info,
            }
            if terminal_event == "TASK_FAILED":
                payload["error"] = "Verification failed"
                payload["verification_results"] = verification_results
            self.event_bus.notify(task_id, terminal_event, payload)

        except Exception as e:
            logging.error(f"❌ Error durante ejecución de tarea {task_id}: {e}", exc_info=True)
            block_info = self._classify_infrastructure_block(e)
            terminal_status = "BLOCKED" if block_info else "FAILED"
            event_type = "TASK_BLOCKED" if block_info else "TASK_FAILED"
            try:
                updated = self.db.finalize_task_attempt(
                    task_id=task_id,
                    attempt_id=attempt_id,
                    status=terminal_status,
                    checkpoint_state="BLOCKED" if block_info else "DONE",
                    checkpoint_plan=None,
                    failed_verification={"success": False, "error": str(e)},
                    replans_count=0,
                    event_type=event_type,
                    event_payload={"task_id": task_id, "error": str(e), "block": block_info},
                    block_info=block_info,
                )
            except Exception as persist_error:
                logging.error(f"❌ No se pudo persistir el estado terminal de {task_id}: {persist_error}")
                return
            if updated:
                self.event_bus.notify(task_id, event_type, {"task_id": task_id, "error": str(e), "block": block_info})

    def get_task(self, task_id: str) -> dict[str, Any] | None:
        """Obtiene la información de la tarea, su estado actual y el último checkpoint."""
        task = self.db.get_task(task_id)
        if not task:
            return None
        checkpoint = self.db.get_latest_checkpoint(task_id)
        task["checkpoint"] = checkpoint
        return task

    def list_tasks(self, limit: int = 20) -> list[dict[str, Any]]:
        """Lista las tareas recientes guardadas en SQLite."""
        return self.db.list_tasks(limit=limit)

    def pause_task(self, task_id: str) -> bool:
        """Pausa una tarea activa sin marcarla como cancelada."""
        if task_id in self._pause_flags:
            self._pause_flags[task_id].set()
            task = self.get_task(task_id)
            curr_state = task.get("current_state", "EXECUTE") if task else "EXECUTE"
            changed = self.db.update_task_status(
                task_id, "PAUSED", current_state=curr_state,
                expected_statuses=("CREATED", "PENDING", "RUNNING", "PAUSED"),
            )
            if changed:
                self.event_bus.publish(task_id, "TASK_PAUSED", {"task_id": task_id, "state": curr_state})
            return changed
        return False

    def resume_task(
        self,
        task_id: str,
        agent_runner: Callable[[str], str] | None = None,
        allow_blocked: bool = False,
        allow_failed: bool = False,
    ) -> bool:
        """Resume a paused task; blocked/failed states require explicit opt-in."""
        task = self.get_task(task_id)
        if not task:
            return False

        status = str(task.get("status", "")).upper()
        allowed = {"CREATED", "PENDING", "PAUSED"}
        if allow_blocked:
            allowed.add("BLOCKED")
        if allow_failed:
            allowed.add("FAILED")
        if status not in allowed:
            return False

        attempt_id = str(uuid.uuid4())
        if not self.db.claim_task_attempt(task_id, attempt_id, tuple(sorted(allowed))):
            return False

        pause_event = threading.Event()
        cancel_event = threading.Event()
        self._pause_flags[task_id] = pause_event
        self._cancel_flags[task_id] = cancel_event

        thread = threading.Thread(
            target=self._run_resume_worker,
            args=(task_id, attempt_id, agent_runner, pause_event, cancel_event),
            daemon=True,
            name=f"CodeAgentResumeWorker-{task_id[:8]}"
        )
        self._active_threads[task_id] = thread
        self.event_bus.publish(task_id, "TASK_RESUMED", {"task_id": task_id})
        thread.start()
        return True

    def _run_resume_worker(
        self,
        task_id: str,
        attempt_id: str,
        agent_runner: Callable[[str], str] | None,
        pause_event: threading.Event,
        cancel_event: threading.Event
    ) -> None:

        try:
            from agent_pipeline import AgentStateMachineController

            task = self.get_task(task_id)
            if not task:
                return

            controller = AgentStateMachineController(workspace_dir=task["project_path"], db_manager=self.db, event_bus=self.event_bus)

            def event_aware_runner(prompt: str) -> str:
                if cancel_event.is_set():
                    raise InterruptedError("CANCELLED")
                if pause_event.is_set():
                    raise InterruptedError("PAUSED")
                self.event_bus.publish(task_id, "TOOL_EXECUTED", {"prompt": prompt[:120]})
                res = ""
                if agent_runner:
                    res = agent_runner(prompt)
                else:
                    try:
                        from tools import agente_desarrollador_codeagent
                        res = str(agente_desarrollador_codeagent.run(prompt))
                    except Exception as ex:
                        res = f"Respuesta de ejecución: {ex}"
                if cancel_event.is_set():
                    raise InterruptedError("CANCELLED")
                if pause_event.is_set():
                    raise InterruptedError("PAUSED")
                return res

            try:
                output_text, metrics = controller.resume_session(
                    session_id=task_id,
                    agent_runner=event_aware_runner,
                    cancel_event=cancel_event,
                    pause_event=pause_event,
                    attempt_id=attempt_id,
                )
            except InterruptedError as ie:
                if str(ie) == "CANCELLED" or cancel_event.is_set():
                    self.db.update_task_status(task_id, "CANCELLED", current_state="DONE", expected_attempt_id=attempt_id)
                    self.event_bus.publish(task_id, "TASK_CANCELLED", {"task_id": task_id})
                    return
                if str(ie) == "PAUSED" or pause_event.is_set():
                    last_chk = self.db.get_latest_checkpoint(task_id)
                    current_st = last_chk.get("state", "EXECUTE") if last_chk else "EXECUTE"
                    self.db.update_task_status(task_id, "PAUSED", current_state=current_st, expected_attempt_id=attempt_id)
                    self.event_bus.publish(task_id, "TASK_PAUSED", {"task_id": task_id, "state": current_st})
                    return
                raise

            if cancel_event.is_set():
                self.db.update_task_status(task_id, "CANCELLED", current_state="DONE", expected_attempt_id=attempt_id)
                self.event_bus.publish(task_id, "TASK_CANCELLED", {"task_id": task_id})
                return

            if pause_event.is_set():
                last_chk = self.db.get_latest_checkpoint(task_id)
                current_st = last_chk.get("state", "EXECUTE") if last_chk else "EXECUTE"
                self.db.update_task_status(task_id, "PAUSED", current_state=current_st, expected_attempt_id=attempt_id)
                self.event_bus.publish(task_id, "TASK_PAUSED", {"task_id": task_id, "state": current_st})
                return

            terminal_status, terminal_event, verifier_passed, verification_results, block_info = (
                self._decide_terminal(metrics)
            )
            updated = self.db.finalize_task_attempt(
                task_id=task_id,
                attempt_id=attempt_id,
                status=terminal_status,
                checkpoint_state="DONE" if terminal_status != "BLOCKED" else "BLOCKED",
                checkpoint_plan=output_text,
                failed_verification=None if verifier_passed else (verification_results or {"success": False}),
                replans_count=metrics.get("replans_count", 0) if isinstance(metrics, dict) else 0,
                event_type=terminal_event,
                event_payload={
                    "task_id": task_id,
                    "output": output_text,
                    "metrics": metrics,
                    "block": block_info,
                },
                block_info=block_info,
            )
            if not updated:
                latest = self.db.get_task(task_id)
                latest_status = (latest or {}).get("status")
                if latest_status == "CANCELLED":
                    self.event_bus.publish(task_id, "TASK_CANCELLED", {"task_id": task_id})
                elif latest_status == "PAUSED":
                    last_chk = self.db.get_latest_checkpoint(task_id)
                    current_st = last_chk.get("state", "EXECUTE") if last_chk else "EXECUTE"
                    self.event_bus.publish(task_id, "TASK_PAUSED", {"task_id": task_id, "state": current_st})
                return
            payload = {
                "task_id": task_id,
                "output": output_text,
                "metrics": metrics,
                "block": block_info,
            }
            if terminal_event == "TASK_FAILED":
                payload["error"] = "Verification failed"
                payload["verification_results"] = verification_results
            self.event_bus.notify(task_id, terminal_event, payload)

        except Exception as e:
            block_info = self._classify_infrastructure_block(e)
            terminal_status = "BLOCKED" if block_info else "FAILED"
            event_type = "TASK_BLOCKED" if block_info else "TASK_FAILED"
            updated = self.db.finalize_task_attempt(
                task_id=task_id,
                attempt_id=attempt_id,
                status=terminal_status,
                checkpoint_state="BLOCKED" if block_info else "DONE",
                checkpoint_plan=None,
                failed_verification={"success": False, "error": str(e)},
                replans_count=0,
                event_type=event_type,
                event_payload={"task_id": task_id, "error": str(e), "block": block_info},
                block_info=block_info,
            )
            if updated:
                self.event_bus.notify(task_id, event_type, {"task_id": task_id, "error": str(e), "block": block_info})

    def cancel_task(self, task_id: str) -> bool:
        """Cancela definitivamente una tarea sin sobrescribir estados terminales."""
        if task_id in self._cancel_flags:
            self._cancel_flags[task_id].set()
        changed = self.db.update_task_status(
            task_id, "CANCELLED", current_state="DONE",
            expected_statuses=("CREATED", "PENDING", "RUNNING", "PAUSED", "BLOCKED", "FAILED"),
        )
        if changed:
            self.event_bus.publish(task_id, "TASK_CANCELLED", {"task_id": task_id})
        # The worker may persist cancellation after the flag is set but before
        # this thread updates the row. Treat that same outcome as success.
        task = self.db.get_task(task_id) if not changed else None
        return changed or bool(task and task.get("status") == "CANCELLED")

    def get_events(self, task_id: str, since_id: int = 0) -> list[dict[str, Any]]:
        """Obtiene la lista de eventos desde un determinado ID."""
        return self.event_bus.get_events(task_id, since_id=since_id)


_global_runtime: CodeAgentRuntime | None = None

def get_runtime() -> CodeAgentRuntime:
    global _global_runtime
    if _global_runtime is None:
        _global_runtime = CodeAgentRuntime()
    return _global_runtime
