# SPEC-014 — Local backend request boundary

## Intent
Restringir las operaciones de escritura del backend a la instancia de escritorio autorizada y al workspace activo.

## Preconditions
El backend recibe una clave de instancia generada aleatoriamente por el lanzador o genera una propia. El cliente inicial se abre con la clave en el fragmento de URL.

## Postconditions
El servidor escucha en IPv4 loopback. Toda petición POST requiere la clave de instancia en `X-CodeAgent-Token`; una clave ausente o incorrecta produce 403. Los orígenes y Host ajenos se rechazan. El guardado ordinario solo acepta rutas resueltas dentro del workspace activo.

## Invariants
El cierre y la aprobación de comandos se someten a las mismas comprobaciones que otras escrituras. La clave no se incluye en respuestas de salud ni en URLs HTTP enviadas al servidor.

## Failure Behavior
Las solicitudes no autorizadas fallan antes de invocar operaciones mutables. Las rutas fuera del workspace se rechazan.

## Observability
Los rechazos devuelven HTTP 403 sin revelar la clave. La clave no debe incluirse en registros de aplicación.

## Testability
`tests/test_server_security.py` cubre origen, Host, credenciales ausentes o inválidas, rutas relativas y absolutas, y enlaces cuando el sistema lo permite. Las pruebas de ciclo de vida ejercen el cierre autenticado.

## Traceability
- Código: `mis_agentes_inteligentes/localcode_server.py`, `desktop_app.py`, `frontend/src/api/apiClient.ts`.
- Pruebas: `tests/test_server_security.py`, `tests/test_e2e_real_lifecycle.py`.
- Impacto y evidencia: `audits/REPOSITORY_SDD_REVIEW_2026-11-28.md`.
- Estado: parcial; no cubre confidencialidad frente a procesos con acceso al entorno o línea de comandos, endpoints de lectura ni carreras de enlaces simbólicos.
