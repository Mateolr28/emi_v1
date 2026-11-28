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
| `GET /api/decisiones/comparacion?id_sesion=` | Solo lectura. De los puntos (origen CASO) que ESA sesión ya decidió, por decisión: lo elegido (`llegada_min`, `cumple`, `km`, `costo`, móviles), la referencia evaluada en el mismo estado con el mismo estimador (reutiliza `casos.revision`) y `misma_movil`. Nunca devuelve puntos sin decidir, de otra sesión ni de turno; las decisiones pendientes no se comparan. `id_sesion` obligatorio (patrón de ids; 422 si falta) |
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
### Qué trae el caso de cada asignación (auditoría final)
- `preferencia` (`PREFERIDA`, `PERMITIDA`, `NO_RECOMENDADA`, `SOLO_ESTABILIZACION`) en las asignaciones de las alternativas (solo ASISTIDA; las elegibles de MANUAL no la llevan, para no revelar el ranking). `posible_traslado` (D06) va en el caso.
- `costo_km` y `costo_hora` (tarifas del catálogo) en cada asignación: `costo = distancia_km × costo_km + viaje_min / 60 × costo_hora`.
- Por alternativa: `llegada_formula_min` y `cumple_formula`, la llegada de la primera móvil si su viaje lo hubiera dado la fórmula (`llegada − viaje + viaje_formula`) y si habría cumplido. Solo cambia el viaje de esa móvil; no cambia reglas ni umbrales. Con la fórmula coinciden con `llegada_primera_min` y `cumple`. Con el modelo en ESC-02-S01: viaje de fórmula 24,48 min (llegada 25,48, excede 20) frente a 14,1 min del modelo (cumple).
- R02 en el caso por escenario: en decisiones de origen CASO con código vigente 01/02 y móvil asignada, cada elemento de `detalle_json` lleva `cumple_r02 = reglas.evaluar_r02(segundos_decision)` (≤ 120 s). Va dentro del JSON existente: sin columnas nuevas ni cambio de versión de esquema. Las pendientes y las de turno (origen SIMULACION, reloj simulado) no lo llevan.

Sin `moviles` la decisión es PENDIENTE y exige `motivo` (`fue_sugerida` queda vacío: no aplica). Si la móvil elegida no estaba entre las alternativas sugeridas, en modo ASISTIDA el `motivo` es obligatorio. El servidor recalcula todas las métricas; reintentar con el mismo `id_decision` y el mismo contenido no duplica la fila.

### Flujo sin filtrar la referencia
1. `GET /api/escenarios/ESC-04/solicitudes`: solo el punto 1 de cada solicitud.
2. `GET /api/casos/ESC-04-S01` (punto 1) y `POST /api/decisiones`.
3. La respuesta del POST (y la de la revisión) trae `siguiente_punto` `{orden, tipo_punto, minuto}` si existe (si no, `null`).
4. `GET /api/casos/ESC-04-S01?orden=2&tras_decision=<id_decision del punto 1>`; el POST del punto 2 lleva `tras_decision` en el cuerpo.
5. `GET /api/casos/ESC-04-S01/revision?id_decision=...&id_sesion=...`.

Abrir una solicitud posterior del escenario parte del estado con las decisiones de REFERENCIA de las anteriores: es deliberado («el pasado del escenario ya ocurrió»); no se bloquea.

### Límites y validación
`motivo` hasta 1000 caracteres; `id_solicitud` 40; `id_movil` 20; `rol` 60; `moviles` máximo 2; `id_decision`, `id_sesion` y `tras_decision` con el patrón `^[A-Za-z0-9_.:-]{1,100}$`; `segundos_decision` entre 0 y 86400. Los mensajes de validación salen en español (las opciones de un `Literal` se dicen «'ASISTIDA' o 'MANUAL'»; un cuerpo que no es JSON se informa sin índices de posición como nombre de campo) y un error no previsto responde 500 «Error interno del servidor» sin traza.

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

## Simulación de turno (F6)
Turno sintético de 4 h en memoria (se pierde al reiniciar el servidor; máximo 20 turnos, se descarta el menos usado). Fotos: `ESC-02` (jueves 18:00) y `ESC-04` (sábado 21:00, cruza la medianoche). Las llamadas se muestrean del histórico ficticio por hora y tipo de día; 200 en 4 h es unas 4 veces el histórico de la franja (~53-55 por día): es un escenario de estrés configurable (`n_llamadas` 1..400). Las resueltas por teléfono no entran a la cola. Sin semilla se usa 2026. Duración operativa: mediana histórica (rótulo «mediana histórica (supuesto; el modelo IA no mejoró la referencia)»; interfaz `EstimadorDuracion` en `turno.py`). El reloj va de 0 a 240; si al llegar a 240 quedan pendientes se permite una prórroga hasta 300.

| Método y ruta | Descripción |
|---|---|
| `POST /api/turnos` `{foto, n_llamadas?, semilla?, despachador?, segundos_por_decision?}` | 201 `{id_turno, estado}`. `despachador`: `"persona"` (por defecto en la API) o `"automatico"`; `segundos_por_decision` 10..600, número estricto (no texto; por defecto 60) |
| `GET /api/turnos/{id}` | Estado: `version`, reloj, cola R01, flota, métricas, rótulos, `terminado`, `despachador`, `segundos_por_decision`, `despachador_libre_en` (minuto; `null` con la persona), `rotulo_despachador` y `ultimas_decisiones` (las 20 más recientes, la más nueva primero) |
| `POST /api/turnos/{id}/avanzar` `{minutos 1..60, desde_version, llamadas_abiertas?}` | Estado más `decisiones_avance` (las decisiones tomadas en ese avance; vacío con la persona). `minutos` estricto (número, no booleano ni texto); `desde_version` obligatorio; `llamadas_abiertas` (hasta 5 ids): las que la persona tiene abiertas y el despachador simulado no toca. Si el registro falla en un avance automático: 503 con el avance deshecho |
| `POST /api/turnos/{id}/despachador` `{despachador, segundos_por_decision?, desde_version}` | Cambia el modo en caliente; devuelve el estado (409 `TURNO_CAMBIO` si la versión no coincide) |
| `GET /api/turnos/{id}/llamadas/{id_llamada}?modalidad=` | Caso para decidir (solo si está en la cola y el turno no terminó); incluye `version` |
| `POST /api/turnos/{id}/decisiones` | 201/200 `{id_decision, creado, registro, estado}`; el cuerpo lleva `id_llamada` y `version_vista` (obligatorio); 409/422/503 como `/api/decisiones` |

### Despachador automático simulado
Un **actor simulado** dentro de la simulación sintética; no decide sobre pacientes reales y no es una decisión humana. Con `despachador="automatico"`, `Turno.avanzar` recorre el avance por eventos y, cuando el despachador está libre en un instante `t`, **recorre la cola R01** (01>02>07>03>06, luego llegada), reevalúa en silencio cada llamada por delante y **toma la primera que tenga alguna alternativa aplicable** (nunca salta una más grave que ya tiene alternativas por esperar un reintento: sin inversión de prioridad). Pasa `segundos_por_decision` segundos simulados decidiendo y la asignación se aplica (y el motor la evalúa de nuevo) en **`t + segundos/60`**, que es un evento: la espera hasta la asignación y R02 incluyen su propio tiempo de decisión. Elige la alternativa **n.º 1** (si no es aplicable, la n.º 2 y siguientes; incluido un plan R04) y la aplica igual que una decisión humana (mismas líneas de tiempo, reservas y `version`). No más de una decisión por intervalo. Solo actúa en instantes anteriores al final del avance, por lo que el resultado no depende de cómo se parta el avance (misma semilla y mismos pasos, mismas decisiones).
- **Eventos de despertar**: llegada de una llamada, fin de la ocupación del despachador, el instante en que una móvil pasa a estar libre (inicio de los tramos libres futuros de su línea de tiempo) y un despertar cada `REINTENTO_MIN` = 3 min simulados por cada llamada pendiente (solo despierta: no salta a nadie). Si ninguna llamada tiene alternativas, el despachador no consume tiempo y espera al siguiente evento.
- **Sin alternativas aplicables**: la llamada queda PENDIENTE con el motivo «Sin móviles elegibles en este momento (despachador simulado)» o «Ninguna recomendación aplicable en este momento (despachador simulado)». Esa pendiente **solo vive en memoria y en el feed** (una entrada, la primera vez): no se guarda en el registro ni consume tiempo. Las pendientes humanas (una persona que decide «sin móvil») sí se guardan.
- **Registro** (esquema v2, sin columnas nuevas): `origen=SIMULACION`, `modalidad=AUTOMATICA` (valor nuevo; la API de ensayos solo acepta `ASISTIDA`/`MANUAL`), `id_sesion=AUTO-<id_turno>` (sesión propia del turno), `id_decision=AUTO-<id_turno>-<llamada>-<intento>`, `segundos_decision` = tiempo simulado configurado, `fue_sugerida=True`, `posicion_sugerida` = la n.º elegida, motivo «Decisión del despachador simulado (recomendación n.º 1)» y la advertencia «decisión del despachador simulado». Se filtran con `GET /api/decisiones?modalidad=AUTOMATICA`. Los identificadores `id_decision` e `id_sesion` que empiezan por `AUTO-` están **reservados**: la API los rechaza a las personas (422, `/api/decisiones` y `/api/turnos/{id}/decisiones`). Si aun así hay un conflicto de identificador en el registro, el turno no se atasca: se anota en el log y en la llamada (`observacion`) y se usa el siguiente sufijo de intento.
- **Persistencia en lote**: el avance acumula las filas y las guarda en UN solo lote al final (`registro.guardar_lote`: anexado al CSV con fsync e índice en memoria de los ids ya guardados, que se descarta si el archivo cambia por fuera). Es todo o nada: si el registro falla (503 `REGISTRO_OCUPADO` / `ERROR_ESCRITURA`, con `Retry-After` si está ocupado) se **restaura el estado previo al avance** (el reloj no se mueve; la `version` sube) y se puede reintentar con el mismo cuerpo y la versión nueva: se recalculan las mismas decisiones con los mismos identificadores.
- **La persona interviene**: las decisiones humanas siguen igual (ASISTIDA/MANUAL). `llamadas_abiertas` (máximo 5; con más, 422) son las llamadas que el cliente tiene abiertas: el simulado no las toma, y si estaba decidiendo una que la persona abrió en ese lapso la suelta y sigue con otra. Es una lista que el cliente reenvía en cada avance (sin estado en el servidor: no hay bloqueos que se queden huérfanos); su límite acota el costo de cada avance. El modo se cambia en caliente con `POST /api/turnos/{id}/despachador` (si el modo no cambia no hace nada ni sube la versión; 409 `TURNO_TERMINADO` en un turno terminado; al pasar a automático queda libre en el reloj actual o cuando terminaba su ocupación, lo que sea más tarde).
- **Idempotencia**: cada turno nuevo tiene un `id_turno` distinto y añade sus propias filas; reavanzar o reintentar el MISMO turno no duplica filas (mismo `id_decision` y contenido). No se reutiliza el registro entre turnos distintos.
- **Feed** `ultimas_decisiones` (persona y simulado): `{id_decision, minuto, id_llamada, codigo, moviles:[{id_movil, rol, tipo_movil}], pendiente, tipo_plan, llegada_min, llegada_ambulancia_min, espera_min, cumple, automatica, modalidad, motivo}`. `llegada_min` es la primera llegada en minutos desde la solicitud. Las métricas añaden `decisiones_automaticas` (solo las asignadas, no las pendientes).

Las decisiones se guardan en el mismo CSV con `origen=SIMULACION`, `id_escenario=TURNO-<foto>-<semilla>` e `id_solicitud=<id_turno>:<T001>` (esquema v2 sin columnas nuevas). Un reintento con el mismo `id_decision` no vuelve a aplicar la asignación.

### Concurrencia optimista y códigos de error
- `version` (entero) sube en cada avance y en cada decisión aplicada. `POST avanzar` lleva `desde_version` y `POST decisiones` lleva `version_vista` (la `version` de la llamada abierta); si no coincide: 409 `TURNO_CAMBIO` («El turno cambió desde que abrió la llamada; vuelva a abrirla.» en decisiones). Un reintento idéntico (mismo `id_decision` ya aplicado) responde 200 aunque la versión haya cambiado.
- Turno terminado: recomendar y decidir responden 409 `TURNO_TERMINADO` («El turno terminó: no se admiten decisiones.»), salvo el reintento idéntico (200).
- Los errores llevan `detail` (español) y, si aplica, `codigo` estable: `TURNO_NO_EXISTE` (404; también cuando el turno se descartó por el límite de 20 en memoria), `LLAMADA_NO_EN_COLA` (404), `LLAMADA_YA_DESPACHADA` (409), `TURNO_TERMINADO`, `TURNO_CAMBIO`, `CONFLICTO_ID` y `DUPLICADO_SESION` (409), `REGISTRO_OCUPADO` y `ERROR_ESCRITURA` (503), `APLICACION_PENDIENTE` (500). `/api/decisiones` añade `codigo` a los equivalentes (`SOLICITUD_NO_EXISTE`, `PUNTO_NO_EXISTE`, `SOLICITUD_CANCELADA`, `CONFLICTO_ID`, `DUPLICADO_SESION`...) sin cambiar su `detail`.
- Coherencia CSV y turno: se calcula todo lo que puede fallar (validación, registro y línea de tiempo sobre copias de las móviles) antes de guardar; luego se guarda y se aplica. Si `guardar` devuelve `creado=false` y el turno no tiene la decisión en memoria (un intento anterior guardó y no llegó a aplicar), se aplica igual. Si aplicar falla tras guardar: error en el log, la llamada sigue en la cola con una `observacion` y la respuesta es 500 `APLICACION_PENDIENTE`; reintentar con el mismo `id_decision` la aplica.

### Modelo del turno
- El generador reparte las llamadas por hora en proporción a la tasa por día (servicios del pool / días distintos del pool), de modo que la hora 00 de ESC-04 (domingo) no queda sobreponderada.
- Móviles `RETORNANDO` de la foto (solo MOV-015 en ESC-02) se modelan `DISPONIBLE` desde el minuto 0 en su zona actual.
- R06 dentro del turno: la llamada desviada vuelve a la cola (`reasignada`, con `observacion`) y se reabre como punto `REASIGNACION` (su `orden` cuenta las decisiones guardadas). La móvil desviada parte desde su zona de origen (aproximación).
- Métricas sin sesgo de supervivencia: el denominador de cumplimiento por código es despachadas medidas + pendientes que ya exceden el objetivo (`cumplen_objetivo`, `denominador_objetivo`, `pendientes_vencidas`, `pct_cumple`); R02 (01/02) usa despachadas + pendientes con espera > 2 min (`cumplen_r02`, `denominador_r02`), medido con el reloj simulado (paso de 1–15 min), no con los segundos de decisión; la espera se informa por separado (`espera_asignacion_media_min` de las despachadas, `espera_actual_media_min` de las pendientes). Km y costo: `km_comprometidos`/`costo_comprometido` suman cada decisión completa; `km_efectivos`/`costo_efectivo` descuentan el tramo no recorrido `(m − salida)/viaje` de la móvil desviada; `km_acumulados` y `costo_acumulado` son los efectivos.

## IA local (F7): Random Forest para el tiempo de viaje y la duración operativa
La IA SOLO estima dos cantidades. Nunca clasifica, no cambia el código clínico ni la elegibilidad por rol, y no decide. Todo es demo académica con datos ficticios: «Entrenado con datos ficticios; métricas de validación temporal; no son resultados productivos».

### Conjuntos de datos (se generan en `datos/entrada/` con `python -m app.preparacion`, módulo `conjuntos_ia`)
- `entrenamiento_viajes.csv`: una fila por participación COMPLETADA con salida y llegada, sin llegada atípica (objetivo `viaje_observado_min`). Variables: valle y distancia del par (zona origen de la móvil -> zona), factor de tráfico y hora de salida, tipo de día, día de la semana, tipo de móvil, código vigente en la asignación, `fecha` (de la asignación, para el corte) y `viaje_formula_min` (valle × factor).
- `entrenamiento_servicios.csv`: una fila por participación con duración válida (`duracion_operativa_min` = liberación - llegada; sin llegada/liberación, negativas, atípicas ni canceladas). Variables: tipo de móvil, código vigente, motivo y discriminador de esa clasificación, hora de llegada, tipo de día, zona y municipio, `fecha`.
- `demanda_historica.csv`: una fila por servicio (fecha_hora, hora, tipo_dia, clasificacion_inicial, zona, comuna, municipio, motivo_consulta, resuelto_telefonicamente).
- Sin fuga: el código es el VIGENTE en la asignación (última clasificación con fecha <= `fecha_hora_asignacion`; una reclasificación posterior no cuenta). Nunca son variables `clasificacion_final`, `requirio_traslado`, `destino`, `estado_cierre`, fin de atención, liberación ni llegada (la hora de llegada del modelo de duración es una estimación: salida + viaje). `conjuntos_ia.PROHIBIDAS_COMO_VARIABLE` lo fija y una prueba lo verifica.

### Entrenamiento (desde `backend/`)
```
..\.venv\Scripts\python.exe -m app.entrenamiento [--corte AAAA-MM-DD] [--semilla N] [--arboles N] [--buscar]
```
- Validación TEMPORAL: se entrena con fecha < corte y se valida con fecha >= corte. Corte por defecto: el primer día que deja al menos el 80 % de los días (los datos van del 2026-03-16 al 2026-05-01: 47 días; corte **2026-04-23**, 38 días de entrenamiento y 9 de validación).
- Viaje: `RandomForestRegressor` (**40 árboles** por defecto, `min_samples_leaf=10`, `random_state=2026`, `n_jobs=1`) que predice el COCIENTE observado/(valle × factor) y lo multiplica por la fórmula (conserva la escala del par de zonas y no necesita IDs de zona). El cociente se recorta al rango observado en entrenamiento (percentiles 1-99). Referencia: valle × factor. Variables: valle, distancia, factor, hora, día de la semana, y one-hot de tipo de día, tipo de móvil y código. Con 200 árboles el MAE es el mismo (híbrido 2,32 min con 40 y con 200 en la validación final; duración 13,53 vs 13,52 min), así que se usan 40 para reducir la latencia (entrenar tarda ~9 s en vez de ~43 s).
- **Viaje híbrido por segmento de código**: dentro del entrenamiento se hace una validación temporal INTERNA (los últimos ~20 % de días del entrenamiento; la final no se toca) y se decide en qué grupos el modelo mejora a la fórmula: `urgente` (01, 02) y `no_urgente` (07, 03, 06). El modelo final se reentrena con todo el entrenamiento (antes del corte). En la validación final se informa el MAE del **híbrido** (modelo en los segmentos activos, fórmula en el resto), del modelo puro, de la fórmula y de una referencia más fuerte (mediana del cociente observado/fórmula por código, calculada en train, × fórmula). El modelo de viaje queda `activo` si el híbrido mejora a la fórmula (`mae_modelo` = híbrido). Los segmentos activos y su evidencia interna (`seleccion_segmentos`) quedan en `metricas.json` y en el artefacto.
- Duración: `RandomForestRegressor` (criterio de error absoluto, `min_samples_leaf=30`, `max_features=0.33`) sobre los minutos. Referencia: mediana por (tipo, código) calculada SOLO con el entrenamiento (respaldo por tipo y global). Además se informa el MAE de la mediana actual de la línea de tiempo (calculada con todos los datos: optimista).
- Hiperparámetros: `entrenamiento.buscar_hiperparametros` (validación temporal interna, semilla fija; `--buscar` la ejecuta y no entrena) elige hoja mínima y `max_features`. En el viaje las diferencias son de ~0,03 min (MAE interno 2,62-2,72 según la hoja); se conserva 10.
- Se guarda en `datos/modelos/` (ignorado por git): `viaje.joblib`, `duracion.joblib` y `metricas.json` (versión de scikit-learn, semilla, fecha, corte, variables, n, MAE por tipo y por código, `activo`, y por archivo el **sha256**, el nº de variables y el tamaño). Escritura atómica: cada archivo se escribe como `.tmp` y se mueve con `os.replace`; `metricas.json` va AL FINAL, así que un fallo deja el juego anterior intacto. El modelo guardado es el validado (no se reentrena con todo). Mismas semilla y datos dan las mismas métricas, predicciones y sha256. La carpeta se puede cambiar con `EMI_MODELOS`.
- **Carpeta de confianza**: `joblib` carga pickles (puede ejecutar código). `datos/modelos` (o `EMI_MODELOS`) debe poder escribirla solo quien entrena. Al cargar se verifica el sha256 ANTES de deserializar (y se deserializan exactamente los bytes verificados), la versión de scikit-learn (de `metricas.json` y del artefacto) y que `n_features_in_` coincida con las variables esperadas; si algo no coincide, el modelo queda inactivo con su motivo. Esto no protege si quien altera un `.joblib` puede alterar también `metricas.json`.
- Reentrenar no afecta a un servidor en marcha: reinícielo para cargar los modelos nuevos. La API carga y precalienta los modelos al arrancar (evento de inicio; si falla, arranca igual con los modelos inactivos).

### Uso en el motor
`EMI_ESTIMADOR_VIAJE` = `formula` | `modelo` | `auto` (por defecto `auto`; un valor desconocido o vacío usa la fórmula y deja un aviso en el log). El modo explícito de un `Catalogo` manda sobre la variable. `auto` usa el modelo solo si existe, la versión y la huella coinciden y está activo (el híbrido mejora a la fórmula), y solo en los códigos de los segmentos activos; para los demás usa la fórmula con `estimador_viaje="formula"`. `modelo` lo FUERZA si está cargado (todos los códigos, aunque no supere a la fórmula; rotulado «forzado» en `estimador_viaje_motivo` y en el panel). Fuera del dominio de entrenamiento (valle mayor que el máximo visto, factor fuera del rango visto, tipo de móvil, código o tipo de día desconocidos) se usa la fórmula con el motivo en `estimador_viaje_motivo`. Cada asignación expone `viaje_min` (el usado), `viaje_formula_min`, `estimador_viaje` (`formula`|`modelo`) y `estimador_viaje_motivo`; la explicación dice «viaje estimado por el modelo IA X min (fórmula: Y min)».
- **El estimador puede cambiar qué regla aplica (R04, D02, cumplimiento) y el costo; nunca sus umbrales, la elegibilidad ni los roles.** Las reglas usan el viaje usado y el costo se calcula con él (la distancia no cambia). La cobertura D03 (≤ 20 min) usa siempre la fórmula; la advertencia lo dice «(cobertura calculada con la fórmula)». Una prueba fija que un caso con R04 por fórmula puede no tenerlo con el modelo y que los umbrales no cambian.
- **El pasado del escenario siempre con fórmula (casos F4)**: la reconstrucción del estado (el simulador que reproduce las decisiones de referencia previas) usa SIEMPRE un catálogo en modo `formula`, como el banco. El estimador configurado se usa SOLO para evaluar el punto actual: elegibles, recomendación, evaluación de la elección y evaluación de la referencia en la revisión. Así la flota, el conjunto de elegibles y los descartes de un punto son idénticos con fórmula y con modelo (una prueba lo comprueba en los 64 puntos). En el turno (simulación sintética) el estimador configurado sí se usa también para aplicar las asignaciones: es el futuro propio de la simulación.
- Revisión: la evaluación de la referencia dice qué estimador usó (`estimador_viaje`); la hoja histórica se calculó siempre con la fórmula valle × factor.
- Predicción en lote: todas las móviles de un punto se predicen con UNA llamada `predict` (N filas; `Catalogo.en_lote`), en `recomendar`, `evaluar_elegibles` y el turno. Abrir los 64 puntos en frío (proceso nuevo, modelos ya cargados): 1,5 s con el modelo (23 ms/punto) frente a 1,1 s con la fórmula (17 ms/punto); la carga de scikit-learn y de los modelos (~3,5 s) se paga al arrancar la API.
- Fallo de predicción: interruptor. El modelo queda inactivo en caché hasta reiniciar, todo el caso usa el mismo estimador (la fórmula) y `GET /api/modelos` lo refleja con su motivo.
- El registro de decisiones guarda en el detalle por móvil (JSON; sin columnas nuevas ni cambio de esquema) `estimador_viaje`, `viaje_formula_min`, `estimador_viaje_motivo` y `modelo_viaje_id` (fecha de entrenamiento + sha256 corto del modelo). `GET /api/decisiones/participaciones` exporta `estimador_viaje`, `viaje_formula_min` y `modelo_viaje_id` (vacíos en registros anteriores).
- El banco F3 usa SIEMPRE la fórmula (reproducible y comparable con la hoja); queda rotulado (`rotulo_viaje`).
- Turno: la duración operativa usa el modelo IA si está activo (rótulo «Duración operativa: modelo IA (MAE X vs mediana Y min)») y, si no, la mediana histórica. Si la predicción falla, cae a la mediana con el origen «mediana (fallo del modelo)». Solo alimenta cuándo queda libre cada móvil.
- Si falta un archivo, `metricas.json` es ilegible, la huella o la versión de scikit-learn difieren, el nº de variables no coincide o el archivo está corrupto, el modelo queda INACTIVO con su motivo y la API sigue funcionando.
- Pruebas: `EMI_ESTIMADOR_VIAJE=formula` y una carpeta de modelos vacía las fija `tests/conftest.py`, que también limpia los casos y catálogos cacheados. El entrenamiento completo es la prueba lenta `-m lenta` (se omite por defecto).

| Método y ruta | Descripción |
|---|---|
| `GET /api/modelos` | Estado y métricas de ambos modelos (híbrido, modelo puro, fórmula, referencia fuerte, por código, segmentos activos), modo de viaje pedido y en uso, segmentos con IA, rótulos. Sin endpoint de entrenamiento (solo CLI) |

## Límites declarados (resumen técnico)
La lista completa está en el `README.md` de la raíz («Límites declarados»). En lo que toca al backend: la IA solo estima (la duración operativa está inactiva y el turno usa la mediana); el modelo cambia resultados en 01/02 (ESC-02-S01 24,5 → 14,1 min y pasa a cumplir), por eso el caso expone el resultado con la fórmula; datos ficticios, factores simulados y centroides de zona; simulación sintética y en memoria (200 llamadas ≈ 4× el histórico, R06 aproximado, RETORNANDO como disponible); sin precarga de decisiones; R02 del turno con el reloj simulado y R02 del caso con los segundos reales; el tiempo de decisión no se suma a la llegada; un solo worker, sin autenticación y CSV local sin control de acceso; carpeta de modelos de confianza (pickles); la referencia está en archivos versionados y solo la API/UI la ocultan; abrir una solicitud posterior parte del pasado de referencia (decidir en orden); las métricas son de datos ficticios y no prueban ahorro real.
