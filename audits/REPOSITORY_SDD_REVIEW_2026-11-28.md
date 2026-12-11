# Auditoría del repositorio y preparación SDD — 2026-11-28

## Alcance y método

Revisión estática de arquitectura, contratos SDD, servidor y límites de confianza, CI, documentación, empaquetado y distribución, complementada con los controles y pruebas indicados abajo. Estado revisado: árbol de trabajo con cambios previos sin confirmar; los resultados no certifican un commit limpio ni sustituyen pruebas de penetración o aceptación en un instalador real. Los informes históricos son evidencia de su versión, no certificación automática del estado actual.

## Hallazgos prioritarios

| Prioridad | Hallazgo y evidencia | Impacto y acción propuesta |
| --- | --- | --- |
| Crítica | `mis_agentes_inteligentes/localcode_server.py:893` escucha en todas las interfaces. `:184` permite cualquier origen; `:397` expone operaciones mutables y `:579` escribe rutas absolutas o relativas sin restringir al workspace ni autenticar la solicitud. | Clientes alcanzables por red y páginas web pueden intentar escribir archivos con los permisos del usuario. Confirmar mediante pruebas aisladas; limitar a loopback, autenticar peticiones, validar origen y confinar rutas reales al workspace, incluyendo enlaces simbólicos. Proteger aprobación y apagado con el mismo límite. |
| Alta | `packaging/manifest.json` copia el paquete principal y React, pero no `sdd_contract`; `agent_pipeline.py:51` lo importa. | Un portátil limpio puede fallar al importar el pipeline. Agregar el módulo y probar un paquete aislado sin acceso al checkout. |
| Alta | `Dockerfile:28` copia `Lanzar_CodeAgent_Desktop.bat`, ausente del árbol; tampoco copia `sdd_contract` ni `frontend/dist`. | La construcción falla en esa instrucción; incluso subsanada, la imagen requiere validación de imports y UI. Definir contrato Docker y probar imagen limpia. |
| Alta | `INV-002` declara inmutabilidad y autoridad estricta; `_ContractWrapper` en `agent_pipeline.py` expone atributos mutables. `ToolPolicyEnforcer` solo aparece en `sdd_contract/integrator.py`, sin integración localizada en el pipeline o la ejecución de herramientas. | No se ha demostrado la aplicación de políticas por tipo de herramienta. Especificar y probar el límite en el punto real de ejecución, incluyendo bypasses y mutación del contrato. |
| Alta | `scripts/sdd_check.py:211` acepta un símbolo si su texto aparece en el archivo; `:82` y `:93` sobrescriben filas duplicadas. El control valida referencias, no comportamiento ni pertenencia semántica. | El PASS estructural puede ocultar referencias incorrectas. Validar símbolos mediante AST, duplicados, identidad de especificación, rutas internas y correspondencia con pruebas ejecutadas. |
| Media | CI usa `python -m unittest discover` y no construye ni valida React. `tests/test_database_path.py` es una función pytest con fixture y no se descubre con unittest; `tests/test_desktop_pipeline_visualization.py` depende de `frontend/dist`. | El conjunto ejecutado por CI no cubre todas las pruebas y depende de un artefacto generado ignorado por Git. Unificar ejecutor, instalar dependencias explícitas, construir frontend y verificar desde checkout limpio en Linux y Windows. |
| Media | `python -m ruff check . --statistics` reporta 544 errores, incluidos siete de sintaxis y cinco nombres indefinidos; CI ejecuta ese comando. | La puerta de lint no está verde en el entorno revisado. Clasificar archivos y corregir por lotes sin ocultar errores funcionales; verificar versiones y exclusiones. |
| Media | `packaging/build_package.py` descarga Python y `get-pip.py` sin comprobación de hash; `packaging/manifest.json` no fija versiones de paquetes. | Las compilaciones no son reproducibles y dependen del contenido remoto. Fijar versiones y hashes, registrar procedencia y probar instalación desconectada cuando corresponda. |
| Media | `README.md` presenta 223 pruebas verdes y certificación actual como afirmaciones generales; `specs/traceability.md` contiene enlaces locales absolutos y evidencia v5.0.0 histórica. | La documentación puede inducir a confundir certificación histórica con estado actual y los enlaces no son portables. Usar enlaces relativos y asociar resultados a commit, entorno y fecha. |
| Media | `specs/README.md` describe solo ocho invariantes aunque existen cinco features; el plan `.kiro/specs/codeagent-sdd-contract/tasks.md` tiene casillas pendientes pese a implementación parcial. | No existe una fuente única de estado operativo. Establecer jerarquía documental y actualizar estados con evidencia, sin marcar como completo lo no demostrado. |

## Inventario SDD y cobertura

Existen `specs/invariants/INV-001` a `INV-008`, `specs/features/SPEC-009` a `SPEC-013`, matriz `specs/traceability.md`, análisis `change/` y evidencia histórica en `audits/`. La cobertura encontrada describe pipeline, contratos, aislamiento, UI, eventos y recuperación de contexto; no se ha establecido cobertura integral de seguridad HTTP, límites de filesystem, empaquetado limpio, API completa, persistencia y migraciones, ni de los flujos React actuales. La existencia de archivos no demuestra conformidad funcional.

## Validación observada

### Seguimiento de validación

- Pytest recopiló 226 pruebas. Excluyendo los dos módulos E2E reales: **222 aprobadas**, dos advertencias; `tests/test_e2e_real_lifecycle.py`: **1 aprobada**; `tests/test_e2e_real_desktop_lifecycle.py`: **2 aprobadas y 1 fallida**. El fallo `test_02_two_real_desktops_isolation_and_chat` se reprodujo dos veces: los puertos de ambas instancias no se liberaron dentro de seis segundos después del intento de cierre. La causa no está determinada; no debe clasificarse como ambiental sin evidencia.
- El ejecutable Python del portátil existente falla al importar `agent_pipeline` por ausencia de `sdd_contract`. Se añadió al manifiesto; una copia aislada de los directorios del manifiesto permite importar el pipeline con el Python del sistema. Esto no equivale a una construcción ni aceptación de un portátil nuevo.
- Docker CLI existe, pero el motor devuelve HTTP 500 incluso fuera del sandbox; construcción y arranque de imagen pendientes. El Dockerfile todavía referencia un archivo ausente.

### Seguimiento adicional

- Se añadieron clave aleatoria por instancia, autenticación de POST, validación de origen y Host, enlace a loopback y confinamiento de escritura; véase `specs/features/SPEC-014-local-backend-boundary.md`. La clave en la URL de arranque se entrega en el fragmento y el frontend la retira de la barra. Persisten las limitaciones documentadas en la especificación: lecturas sin autenticar, carreras de enlaces simbólicos y visibilidad de credenciales para procesos con permisos equivalentes. El control estructural no certifica seguridad completa.
- El E2E de dos escritorios utiliza ahora un servidor Ollama controlado dentro de la prueba, verifica que recibió una petición y comprueba la respuesta `OK`. El módulo de escritorio pasó sus tres casos. La integración con Ollama real se separó en `tests/test_real_ollama_integration.py`, habilitada mediante `CODEAGENT_REAL_CHAT_URL` y opcionalmente `CODEAGENT_REAL_MODEL`; no se ejecutó sin configuración explícita.

- `taskkill` devolvió acceso denegado incluso para un proceso hijo de prueba. El helper E2E ahora termina directamente el proceso padre mediante Python, permitiendo que el monitor cierre el backend; en la última ejecución los dos casos restantes pasaron y la limpieza del caso de dos escritorios no falló, pero ese caso agotó los 90 segundos esperando la respuesta del chat con `gpt-4o-mini` y una clave ficticia. El flujo de chat real sigue sin validarse de forma reproducible.
- Se corrigió el Dockerfile para construir React e incluir `sdd_contract`, y se eliminó la referencia al lanzador inexistente. La construcción de imagen aún no pudo ejecutarse: el motor Docker responde HTTP 500.

- `python scripts/sdd_check.py`: PASS estructural (8 invariantes y 5 features).
- `python scripts/sdd_check.py --test-adversarial`: PASS 13/13 casos incluidos; no cubre todos los falsos positivos descritos arriba.
- `npm run build`: PASS; `npm run lint`: exit 0 con cuatro advertencias.
- `python -m ruff check . --statistics`: FAIL, 544 diagnósticos en el entorno local.
- Pruebas dirigidas de la iteración previa: 46 pasaron con una advertencia. La suite completa mostró al menos un fallo y se interrumpió antes del resumen, por lo que no se identificó su causa ni se dispone de un resultado global. No se ejecutó Docker ni se construyó un instalador limpio.

## Plan de conversión SDD

1. Contener la superficie HTTP y definir contratos de confianza y autorización; crear pruebas negativas para origen, acceso remoto, rutas, symlinks, aprobación y apagado.
2. Reparar distribución portátil y Docker; producir pruebas de arranque desde artefactos limpios, sin importar recursos del checkout.
3. Definir las especificaciones faltantes de API, seguridad, persistencia, ciclo de tareas, UI y distribución. Para cada requisito: ID estable, alcance, precondiciones, resultados, errores, invariantes y criterios de aceptación observables.
4. Conectar cada requisito con implementación, pruebas ejecutables y evidencia asociada a commit y entorno. Distinguir borrador, implementado, verificado y certificado; retirar la inferencia de conformidad basada solo en presencia.
5. Fortalecer el comprobador y CI: rechazar duplicados y referencias falsas, ejecutar pruebas Python y frontend desde checkout limpio, construir distribución e incluir Windows. Registrar fallos ambientales sin declararlos éxitos.
6. Reconciliar documentación y planes históricos con el estado comprobado; mantener un registro de decisiones y cambios con impacto y regresiones.

## Límites

La revisión identifica riesgos y prioridades con evidencia localizada, pero no constituye certificación de seguridad ni demuestra cobertura exhaustiva de todos los caminos, dependencias o plataformas. La conversión SDD requiere ejecutar el plan y verificar cada contrato; este informe es su línea base, no su cierre.
