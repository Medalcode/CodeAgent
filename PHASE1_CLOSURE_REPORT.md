# Fase 1 - P0 Integrity Hardening: informe de cierre

Fecha: 2026-12-03 (reconciliacion 2026-12-04)

## Estado

**PHASE 1 - QUALITY GATE BLOCKED** (registro de la declaracion inicial y motivo del bloqueo).

**Reconciliacion 2026-12-04:** evidencia Ruff y Desktop E2E completada; estado propuesto para revision: **PHASE 1 - READY FOR CONDITIONAL ACCEPTANCE**. No se declara PASSED por la incertidumbre residual del fallo historico Desktop E2E no reproducido.

La declaracion anterior "Fase 1 queda superada..." no estaba suficientemente respaldada: faltaba evidencia indispensable del defecto E2E Desktop solicitado (causa raiz, ownership/terminacion forzada/liberacion de puerto/huérfanos/segunda instancia, 5 ejecuciones consecutivas dedicadas con artefactos) y el diferencial Ruff no estaba reconciliado matematicamente contra HEAD real con el mismo alcance/configuracion. Se conserva el historial de validacion abajo.

## Implementado

- Ciclo de vida canonico con `PENDING`, `RUNNING`, `PAUSED`, `COMPLETED`,
  `FAILED`, `BLOCKED`, `CANCELLED`; alias legacy `CREATED` y `RESUMING`;
  matriz central de transiciones.
- `BLOCKED` estructurado con codigo, descripcion, evidencia, checkpoint y
  evento `TASK_BLOCKED`, reanudable solo con opt-in explicito.
- `CheckEvidence` y decision canonica en `VerificationEngine.evaluate_checks()`.
  El pipeline solo ejecuta/recoge evidencia.
- Fail closed: sin `authority == "VerificationEngine"` el runtime degrada a
  `FAILED`. Checks requeridos solo pasan con `PASS` exacto.
- Finalizacion atomica de estado terminal, checkpoint y evento mediante
  `attempt_id`/CAS; workers obsoletos no pueden sobrescribir intentos nuevos.
- Clasificacion de fallos de infraestructura (Ollama, Ruff, timeout) como
  `BLOCKED` en lugar de `FAILED`.
- Aliases de importacion estables: `agent_pipeline`, `tools`, `runtime`,
  `storage` y sus submodulos son el mismo objeto sin importar el orden.
- Evidencia estructurada en `test_lifecycle_integrity.py`, ampliacion de
  `test_runtime_terminal_integrity.py` y nueva regresion TI-1 en
  `test_module_identity_ti1.py`.

## Reconciliacion Ruff (misma config/alcance/Ruff 0.16.7, JSON reproducible)

| Base | Incidencias |
|---|---:|
| HEAD `6c58277` (worktree aislado, `pyproject.toml`) | 544 |
| Worktree actual | 514 |
| Delta | +0 nuevas, -30 eliminadas |

Balance: **544 + 0 - 30 = 514**. Las 30 eliminaciones son incidencias reales removidas/desplazadas por los fixes de Fase 1 (imports/whitespace/unused/f-string/unused var/import sort/SIM210 en archivos tocados) y no por exclusiones ni cambios de config. No se modifico `accidental_complexity.py` ni se uso `ruff --fix` global. El artefacto anterior `artifacts/phase1-quality-gate/ruff-head.json` era invalido (`[]` con stderr "No Python files found...") y no se usa como baseline.

## Evidencia Desktop E2E

- Historico: `artifacts/phase1-quality-gate/e2e-isolated.stdout.log` (02-12-2026) muestra `test_02_two_real_desktops_isolation_and_chat` FAILED: "El puerto 51474 del backend B no fue liberado tras cerrar Desktop B".
- Prueba existente `tests/test_e2e_real_desktop_lifecycle.py` valida: identidad backend, aislamiento A/B (PID, process_id, instance_id, puerto, parent_pid distintos), CHAT real Nivel 1 sin tools/verifier, cierre Desktop A libera puerto A y B sigue vivo con mismo instance_id, cierre B libera puerto B, crash abrupto padre mata backend por parent monitor.
- Ejecuciones recientes observadas: 1 pasada (3 passed, 87.88s) + 4 consecutivas (3 passed cada una) = **5 ejecuciones aprobadas** en el worktree actual. No se reprodujo el fallo historico.
- Clasificacion: **NOT_REPRODUCED** en baseline actual con evidencia existente; el fallo historico permanece como riesgo intermitente no explicado por evidencia de causa raiz. No se modifica `desktop_app.py`/`localcode_server.py`.

## Validacion

- `pytest --collect-only -q`: 248 tests recolectados.
- `pytest -q`: 248 passed, 4 subtests passed.
- `python -m unittest discover -s tests`: Ran 238 tests, OK.
- `python scripts/sdd_check.py`: PASS.
- `python scripts/sdd_check.py --test-adversarial`: PASS (13/13).
- `python -m ruff check .`: 514 incidencias (HEAD 544, mismo config/alcance, Ruff 0.16.7, JSON reproducible). Sin regresiones nuevas.
- Artefactos Ruff reproducibles: `artifacts/phase1-quality-gate/ruff-head-reconciled.json`, `ruff-current-reconciled.json`, `ruff-reconciliation.txt` (excluidos del commit).
- `git diff --check`: PASS.

## Riesgos residuales

| Riesgo | Impacto | Evidencia | Alcance |
|---|---|---|---|
| `SKIP_SUBPROCESS_TESTS` contaminacion global | Medio | `tests/test_persistence_canonical.py` setea env a nivel modulo | Tests/proceso; mitigado localmente en nuevos tests |
| Workers tardios en teardown (`unable to open database file`) | Bajo | logs observados en pytest, suite pasa | runtime/test teardown |
| Dependencia Ollama en E2E real | Medio | E2E usa backend/local model; puede dar 500 transitorio | `tests/test_e2e_real_desktop_lifecycle.py` |
| Deuda Ruff preexistente | Bajo/Medio | 514 incidencias heredadas | repo amplio; fuera de alcance |
| Fallo historico Desktop E2E intermitente | Medio | artefacto e2e-isolated fallo puerto B; no reproducido en 5 corridas actuales | lifecycle desktop; incertidumbre residual |

## Recomendacion

Solicitar revision arquitectonica. No iniciar Fase 2. No commit/push/merge sin autorizacion.
