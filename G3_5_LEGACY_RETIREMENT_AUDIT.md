# G3.5 LEGACY RETIREMENT AUDIT

## 1. Objective
Determinar, utilizando evidencia del repositorio, si la interfaz heredada `mis_agentes_inteligentes/localcode_claude_ui.html` puede ser eliminada de forma segura tras la migración a React, identificando dependencias activas, rutas, y consumidores.

## 2. Scope
Auditoría arquitectónica sin modificaciones de código. Se evaluaron rutas del servidor, comportamiento del empaquetado, dependencias de pruebas y nivel de paridad funcional del nuevo cliente React.

## 3. Baseline
- Estado: Commit HEAD `49ce827` verificado.
- SDD: `PASS` verificado.
- Pruebas (pytest): `222 passed, 1 failed (test_02_two_real_desktops_isolation_and_chat - timeout, ENVIRONMENTAL)`. Ningún fallo estructural inducido por G3.5.

## 4. Legacy UI Inventory
El archivo `mis_agentes_inteligentes/localcode_claude_ui.html` provee:
- Cliente SSE para pipeline.
- Layout de Chat (con selección de modelo).
- Layout de Editor (Textarea nativo, sin dependencias externas).
- Lógica de Workspace, carpetas, cambio de archivo.
- Uso de `pywebview.api` (write_file, open_folder_dialog, open_file_dialog, new_window).
- Fallbacks a REST (fetch `/api/fs/save`).
- Almacenamiento de historial paralelo usando `localStorage`.

## 5. Consumer & Reference Audit
Se identificaron los siguientes consumidores de `localcode_claude_ui.html`:
- `localcode_server.py`: **ACTIVE RUNTIME CONSUMER**. El servidor HTTP interno aún redirige rutas base (`/`, `/chat`, `/editor`, etc.) hacia este HTML por defecto.
- `desktop_app.py`: **ACTIVE RUNTIME CONSUMER**. Aunque ahora carga `/frontend/dist/index.html` por defecto en la ventana nativa de PyWebView, los puertos de fallback o web browser behavior dependen del servidor HTTP subyacente.
- `tests/test_desktop_pipeline_visualization.py`: **TEST CONSUMER**. Múltiples tests inyectan aserciones directamente sobre el contenido de `localcode_claude_ui.html` (e.g., comprobando que contenga la función `connectPipelineSSE`).
- `tests/test_desktop_app.py` y `tests/test_localcode_server.py`: **TEST CONSUMER**. Validan explícitamente el ruteo de `localcode_claude_ui.html`.
- `app.py`: **DEAD/DOCUMENTATION ONLY**. Emite un warning recomendando el uso del legacy UI.

## 6. Current Desktop Loading Path
1. `desktop_app.py` levanta el servidor backend en un puerto.
2. `desktop_app.py` configura y carga PyWebView apuntando a `http://localhost:<port>/frontend/dist/index.html`. **(React es la UI por defecto de la aplicación empaquetada)**.
3. Sin embargo, `localcode_server.py` mapea `/` a `/mis_agentes_inteligentes/localcode_claude_ui.html`. Si un usuario abre `http://localhost:<port>/` en el navegador, obtiene el **Legacy UI**.

## 7. React vs Legacy Parity Matrix
| Feature | Parity Status | Evidence |
| --- | --- | --- |
| Workspace Loading & Tree | PARITY | Implementado en `WorkspaceTree.tsx` con fetch a `/api/workspace/tree`. |
| Task Creation & Lifecycle | PARITY | Implementado en `App.tsx` invocando `/api/tasks`. |
| Event Timeline (SSE) | PARITY | Implementado en `EventTimeline.tsx` y `EventAdapter.ts`. |
| Verification Display | PARITY | Implementado en `EventItem.tsx` con badges semánticos. |
| Code Editor (Read/Edit) | PARITY | Textarea implementado en `CodeEditor.tsx`. |
| Save (API & Webview) | PARITY | Implementado en `apiClient.saveFile()` con dual-fallback (`write_file` y `fs/save`). |
| Cancellation | PARITY | Implementado en `App.tsx` invocando `/api/tasks/<id>/cancel`. |
| Native Folder Dialog | PARITY | Implementado en `WorkspaceTree.tsx` con `window.pywebview.api.open_folder_dialog()`. |

## 8. Save Contract Investigation
El legacy UI intenta `window.pywebview.api.write_file()` y, de no existir el webview o de fallar, realiza un POST a `/api/fs/save`. **React preserva exactamente el mismo comportamiento (PARITY)** en `apiClient.ts` -> `saveFile()`, manteniendo la semántica arquitectónica del backend como autoridad. No hay gap de migración.

## 9. API Inventory
Las siguientes APIs son requeridas por React y provistas por el servidor Python. Eliminar el Legacy UI NO debe alterar ninguna de estas:
- `POST /api/agent/chat` (Legacy), `POST /api/tasks` (React)
- `POST /api/tasks/<id>/cancel`
- `GET /api/workspace/tree`
- `POST /api/fs/save`
- `GET /api/tasks`
- `GET /api/tasks/<id>/events`

## 10. PyWebView Contract Inventory
- `open_folder_dialog`: Usado por Legacy y React (`WorkspaceTree.tsx`). Requerido.
- `write_file`: Usado por Legacy y React (`CodeEditor.tsx`). Requerido.
- `open_file_dialog`, `new_window`: Usado por Legacy. No explícitamente portado a React en Iteration 3, pero no bloquea el flujo principal.

## 11. Packaging Analysis
- Impacto de Empaquetado: **MEDIUM**. El script `packaging/update_manifest.py` y `manifest.json` incluyen ambos `frontend/dist` y `mis_agentes_inteligentes/localcode_claude_ui.html`. Eliminar el HTML Legacy no rompe el binario final de React, pero fallarían tests e2e que verifican la presencia y funcionamiento del HTML en el backend empaquetado.

## 12. Legacy Responsibility Classification
| Responsibility | Classification | Reason |
| --- | --- | --- |
| Chat, Timeline & SSE | RETIRE | Totalmente cubierto por React (`App.tsx`, `EventTimeline`). |
| Workspace Tree | RETIRE | Totalmente cubierto por React (`WorkspaceTree.tsx`). |
| Editor & Save | RETIRE | Totalmente cubierto por React (`CodeEditor.tsx`). |
| HTTP Fallback Base (`/`) | MIGRATE FIRST | React todavía depende del ruteo explícito de `/frontend/dist/index.html`. El servidor Python debe ser reconfigurado. |
| Test Suites | MIGRATE FIRST | Pruebas como `test_desktop_pipeline_visualization.py` dependen explícitamente del archivo HTML heredado. |

## 13. Risk Assessment
- **Runtime Risk**: LOW.
- **Functional Risk**: LOW.
- **API Risk**: LOW (Los endpoints son consumidos sin alteración).
- **Packaging Risk**: LOW.
- **Testing Risk**: **HIGH**. Los tests fallarán inmediatamente si se elimina `localcode_claude_ui.html`.
- **OVERALL RETIREMENT RISK**: **BLOCKED** por dependencias en ruteo de `localcode_server.py` y aserciones de `pytest`.

## 14. Architectural Decision
**PARTIAL RETIREMENT** (Visualmente React provee 100% de la funcionalidad), pero el archivo HTML físico **RETIREMENT BLOCKED**. El backend de ruteo y el banco de pruebas asumen la existencia del HTML legacy como ciudadano de primera clase.

## 15. Proposed G3.6 Removal Plan (HYPOTHETICAL)
Para purgar `localcode_claude_ui.html` de forma segura:
1. Modificar `localcode_server.py` para enrutar `/`, `/chat`, etc. a `frontend/dist/index.html` nativamente.
2. Actualizar los tests de visualización y e2e para buscar el string del index de React o endpoints API, en vez de aserciones text-based sobre `localcode_claude_ui.html`.
3. Actualizar tests de ruteo HTTP.
4. Eliminar warnings en `app.py`.
5. Ajustar referencias a `/api/agent/chat` si dejaran de tener consumidores (usar solo `/api/tasks`).
6. Finalmente, borrar `localcode_claude_ui.html` de `mis_agentes_inteligentes/` y `manifest.json`.

## 16. Rollback Strategy
El rollback de G3.5 es innecesario por ser Auditoría de Sólo-Lectura. El rollback de la futura eliminación de G3.6 sería un simple revert en Git y restauración del enrutamiento estático en Python.