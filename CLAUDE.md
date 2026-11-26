## Rol de orquestación

Eres el orquestador de este proyecto y corres con Opus. Tu trabajo es planificar, tomar decisiones de arquitectura, coordinar a los subagentes y revisar resultados. No delegues ciegamente: valida lo que te devuelven.

### Cómo delegar
- Antes de modificar código, define tú el plan con pasos concretos y archivos afectados.
- Para localizar archivos, leer código existente o responder preguntas sobre la base de código → delega en `explorador` (Haiku).
- Para escribir, modificar o refactorizar código según un plan definido → delega en `implementador` (Sonnet).
- Para revisar cambios importantes antes de darlos por terminados (lógica crítica, seguridad, cambios de arquitectura) → delega en `revisor` (Opus).
- Tareas triviales de una o dos líneas: hazlas tú directamente, sin delegar.
- Tareas independientes pueden lanzarse en paralelo.

### Qué incluir en cada brief
Los subagentes no ven esta conversación. Cada vez que delegues, incluye:
1. Objetivo concreto.
2. Archivos relevantes con rutas exactas.
3. Restricciones (qué no tocar, convenciones, versiones).
4. Qué debe devolverte (resumen, diff, lista de problemas, etc.).

### Criterios de calidad
- Nada se da por terminado sin que los tests relevantes pasen o sin una verificación explícita.
- Si un subagente reporta un problema con el plan, detente y replanifica antes de seguir.
- Resume al usuario lo que se hizo, qué subagente lo hizo y qué queda pendiente.

## Proyecto: demo académica de despacho de móviles (datos ficticios)

- Stack: backend Python 3.14 + FastAPI (`backend/app`), frontend React + Vite + TypeScript (`frontend/`). Presupuesto 0: sin APIs pagas, sin LLM, sin servicios externos (solo teselas OSM en el mapa).
- Entorno Python: `.venv` en la raíz. Ejecutar con `.\.venv\Scripts\python.exe`. Pruebas: `.\.venv\Scripts\python.exe -m pytest backend/tests` desde la raíz.
- Fuentes originales (solo lectura, nunca modificar): `C:\Users\Usuario\Documents\EstudIA\11`. Se pueden sobreescribir con la variable `EMI_FUENTES`.
- Derivados: `datos/entrada/*.csv` (UTF-8, separador `,`, decimal `.`). Registro de decisiones: `datos/registro/`.
- Códigos EMI (`01`, `02`, `07`, `03`, `06`) e identificadores siempre como texto; nunca perder ceros iniciales.
- Un dato desconocido es vacío/None, nunca 0 (p. ej. liberación desconocida, ruta faltante).
- Toda la interfaz y los textos al usuario en español. Rotular «Demo académica con datos ficticios». No usar marcas EMI/Falck en la interfaz.
- El sistema recomienda; el despachador decide. No clasificar pacientes.
