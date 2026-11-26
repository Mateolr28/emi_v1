# Backend - demo académica con datos ficticios

El sistema recomienda; el despachador decide. Todos los comandos desde la raíz del proyecto salvo el arranque de la API.

## Datos
- Fuentes originales (solo lectura): `C:\Users\Usuario\Documents\EstudIA\11` (o la carpeta de `EMI_FUENTES`).
- Preparar los derivados en `datos/entrada/*.csv` (F1): `.\.venv\Scripts\python.exe -m app.preparacion` (desde `backend/`).
- Registro de decisiones: `datos/registro/decisiones.csv` (se crea vacío al primer uso; ruta configurable con `EMI_REGISTRO`).

## Pruebas
```
.\.venv\Scripts\python.exe -m pytest backend/tests
```
Las pruebas de la API usan un registro temporal (`EMI_REGISTRO` en `tmp_path`).

## Banco de reproducción (F3)
Desde `backend/`:
```
..\.venv\Scripts\python.exe -m app.banco --politica referencia
..\.venv\Scripts\python.exe -m app.banco --politica motor
..\.venv\Scripts\python.exe -m app.banco --escenario ESC-04
```
Escribe `datos/resultados/banco_<politica>.csv` y `banco_<politica>_resumen.csv`.

## API (F4)
Desde `backend/` (ejecutar con **un solo worker**: no use `--workers`; el candado entre procesos del registro es solo de último recurso):
```
..\.venv\Scripts\python.exe -m uvicorn app.api:app --reload --port 8000
```
Documentación interactiva en http://127.0.0.1:8000/docs. CORS solo para `http://localhost:5173` y `http://127.0.0.1:5173`.

| Método y ruta | Descripción |
|---|---|
| `GET /api/salud` | Estado |
| `GET /api/catalogo` | Zonas, bases, móviles, centros |
| `GET /api/escenarios` | Escenarios (sin decisiones de referencia) |
| `GET /api/escenarios/{id}/solicitudes` | Solicitudes y SOLO su punto de decisión 1 (orden, tipo, minuto) |
| `GET /api/casos/{id_solicitud}?orden=1&modalidad=ASISTIDA\|MANUAL&tras_decision=` | Estado del caso; MANUAL sin ranking ni explicaciones. `orden > 1` exige `tras_decision` (403 si falta o no corresponde); solicitud cancelada: 409 |
| `POST /api/decisiones` | Guarda la decisión (201 creada, 200 ya existía, 403 punto posterior sin `tras_decision`, 409 conflicto/duplicado de sesión/cancelada, 422 validación, 500 registro con formato inesperado, 503 fallo de escritura o registro ocupado) |
| `GET /api/decisiones?escenario=&codigo=&modalidad=&origen=` | Decisiones guardadas (nunca crea archivos; 503 si no se puede leer) |
| `GET /api/decisiones/participaciones` | Una fila por móvil de cada decisión |
| `GET /api/casos/{id}/revision?orden=1&id_decision=...&id_sesion=...` | Referencia y comparación; 403 hasta que la decisión esté guardada en esa sesión |
| `GET /api/banco/resumen?politica=referencia\|motor` | Resumen del banco (calculado una vez). Vista de análisis: trae un campo `aviso` («consúltelo después de los ensayos») |
| `GET /api/indicadores` | KPI y línea base ficticia |

Ejemplo de cuerpo de `POST /api/decisiones` (plan R04):
```json
{"id_decision": "uuid-generado-por-el-cliente", "id_sesion": "uuid-de-la-sesion-del-navegador",
 "id_solicitud": "ESC-04-S01", "orden": 1,
 "modalidad": "ASISTIDA", "segundos_decision": 12.5,
 "moviles": [{"id_movil": "MOV-016", "rol": "PRIMER_RESPONDIENTE_ESTABILIZACION"},
             {"id_movil": "MOV-013", "rol": "ATENCION_Y_TRASLADO"}],
 "motivo": null}
```
Sin `moviles` la decisión es PENDIENTE y exige `motivo` (`fue_sugerida` queda vacío: no aplica). Si la móvil elegida no estaba entre las alternativas sugeridas, en modo ASISTIDA el `motivo` es obligatorio. El servidor recalcula todas las métricas; reintentar con el mismo `id_decision` y el mismo contenido no duplica la fila.

### Flujo sin filtrar la referencia
1. `GET /api/escenarios/ESC-04/solicitudes`: solo el punto 1 de cada solicitud.
2. `GET /api/casos/ESC-04-S01` (punto 1) y `POST /api/decisiones`.
3. La respuesta del POST (y la de la revisión) trae `siguiente_punto` `{orden, tipo_punto, minuto}` si existe (si no, `null`).
4. `GET /api/casos/ESC-04-S01?orden=2&tras_decision=<id_decision del punto 1>`; el POST del punto 2 lleva `tras_decision` en el cuerpo.
5. `GET /api/casos/ESC-04-S01/revision?id_decision=...&id_sesion=...`.

Abrir una solicitud posterior del escenario parte del estado con las decisiones de REFERENCIA de las anteriores: es deliberado («el pasado del escenario ya ocurrió»); no se bloquea.

### Límites y validación
`motivo` hasta 1000 caracteres; `id_solicitud` 40; `id_movil` 20; `rol` 60; `moviles` máximo 2; `id_decision`, `id_sesion` y `tras_decision` con el patrón `^[A-Za-z0-9_.:-]{1,100}$`; `segundos_decision` entre 0 y 86400. Los mensajes de validación salen en español y un error no previsto responde 500 «Error interno del servidor» sin traza.

### Registro de decisiones (`datos/registro/decisiones.csv`, versión de esquema 2)
- Columnas nuevas respecto a la versión 1: `id_sesion`, `r04_en_condiciones`, `revision_vista_en` (se registra siempre vacía: no se actualiza porque los GET no escriben). `fecha_hora_registro` es ISO con zona America/Bogota (`-05:00`; usa `zoneinfo`, con desfase fijo de -5 h si no hubiera tzdata).
- Una sola decisión por (`id_sesion`, solicitud, orden): otra con distinto `id_decision` responde 409 «Ya registró una decisión para este punto en esta sesión». La revisión exige el `id_sesion` de la decisión.
- Concurrencia: `threading.Lock` y archivo `<registro>.lock` (`O_CREAT|O_EXCL`, reintentos hasta 5 s, candado de más de 30 s se considera abandonado y se elimina); si no se obtiene, 503 reintentable con `Retry-After`. Aun así, ejecute con un solo worker.
- Inyección de fórmulas: los textos del cliente (`motivo`, `id_decision`, `id_sesion`) que empiezan por `=`, `+`, `-`, `@`, tab, retorno de carro o `'` se guardan con un `'` delante; la API (y la lectura) devuelve el texto original. La regla de lectura es inequívoca (se quita un `'` inicial solo si lo sigue un carácter peligroso u otro `'`). Las columnas numéricas no se tocan.
- Un archivo con encabezado distinto (otra versión) o con valores no convertibles hace que la API responda 500 con el mensaje «El registro de decisiones tiene un formato distinto al esperado (versión de esquema 2)…; respáldelo y revíselo» (con el número de fila si aplica). Los GET nunca crean ni modifican el archivo; solo el primer POST lo inicializa. Se lee con `utf-8-sig`.

### Reglas de registro de la decisión
- R04 elegido por la persona se registra con fidelidad, sin bloquear. `r04_en_condiciones` es `True` solo si ninguna ambulancia viable cumplía el objetivo y la VMD llega al menos 12 min antes que la primera ambulancia viable; `False` añade la advertencia «R04 fuera de condiciones del motor: <motivo>»; vacío si el plan no es R04. VMD sola en 01/02 advierte «ambulancia no asignada por la persona».
- `cumple` de un R04 se mide por la primera llegada (la VMD), igual que en el motor.
- Punto `PLAN_AMBULANCIA` (segunda móvil de un R04): el rol mostrado y aceptado es `ATENCION_Y_TRASLADO`; `cumple` y `margen_min` quedan vacíos (no medible: lo medido es la primera llegada del punto principal).
- Punto `APOYO_MEDICO`: la sugerencia es el apoyo D07 (VMD con rol `APOYO_MEDICO`) del plan del punto principal; elegirla cuenta como sugerida (posición 1) y no exige motivo.
