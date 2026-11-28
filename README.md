# Torre de despacho: demo académica de apoyo a la decisión de despacho de móviles

**Demo académica con datos ficticios.** Aplicación local que, para una solicitud ya clasificada,
recomienda qué móvil o móviles enviar y explica por qué. **La persona decide**: el sistema solo
recomienda. No lleva marcas de ninguna organización.

## Qué hace

Interfaz web en español con cuatro vistas:

| Vista | Para qué sirve |
|---|---|
| **Caso por escenario** | Abre una solicitud de uno de los 14 escenarios de referencia, en modo ASISTIDA (ranking, explicación, descartes, compatibilidad de cada móvil con el código, «Posible traslado», tarifas y, si decide el modelo, el resultado con la fórmula) o MANUAL (sin ranking ni preferencias). La persona elige, confirma y después ve la revisión con la decisión de referencia. En 01/02 el cronómetro avisa al pasar de 2 min (R02). |
| **Simulación de turno** | Turno sintético de 4 h con llamadas muestreadas del histórico ficticio, cola por prioridad, reloj que avanza, flota en mapa y métricas sin sesgo de supervivencia. |
| **Indicadores** | Gráficas propias (sin Power BI): ensayos (con R02 en 01/02), cumplimiento con denominador, planes R04, km y costo, comparación con la referencia (banco), **sus ensayos frente a la referencia** (solo los puntos que su sesión ya decidió) y línea base ficticia. Carga diferida (React.lazy). |
| **Modelos IA** | Panel (botón de la barra superior) con el estado y las métricas reales de los dos modelos. |

## Qué NO hace

- No clasifica pacientes ni cambia el código clínico: la solicitud llega ya clasificada.
- No decide: recomienda, y la decisión queda registrada como de la persona.
- No usa tráfico en vivo, GPS ni sistemas reales. El tráfico es un factor horario de datos ficticios.
- No es un producto: es una demo académica local, sin autenticación ni alta disponibilidad.
- No trae decisiones precargadas: el registro empieza vacío (puede traer ensayos previos si ya se usó).

## Requisitos y presupuesto

- Windows, PowerShell, **Python 3.14** y **Node 24** (con `npm`).
- Presupuesto **0 COP**: todo corre en el equipo, sin APIs de pago, sin LLM y sin servicios en la nube.
- Única dependencia de red: las teselas de OpenStreetMap del mapa base (con su atribución). Sin
  internet la aplicación funciona; el mapa se ve sin fondo y la flota sigue en las tablas.

## Puesta en marcha (PowerShell, desde la raíz del proyecto)

1. Crear el entorno virtual:

```powershell
python -m venv .venv
```

2. Instalar el backend:

```powershell
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

3. Preparar los datos derivados en `datos\entrada` (desde `backend`; el argumento es la carpeta de
   fuentes originales; sin argumento se usa `EMI_FUENTES` y, si falta, la carpeta por defecto
   `C:\Users\Usuario\Documents\EstudIA\11`):

```powershell
cd backend
..\.venv\Scripts\python.exe -m app.preparacion "C:\Users\Usuario\Documents\EstudIA\11"
cd ..
```

4. Entrenar los modelos de IA (desde `backend`, unos 9 s; escribe en `datos\modelos`):

```powershell
cd backend
..\.venv\Scripts\python.exe -m app.entrenamiento
cd ..
```

5. Levantar la API en el puerto 8000 (un solo worker; documentación en http://127.0.0.1:8000/docs):

```powershell
.\.venv\Scripts\python.exe -m uvicorn app.api:app --app-dir backend --port 8000
```

6. En otra terminal, instalar y levantar la web en el puerto 5173 (puerto fijo):

```powershell
cd frontend
npm install
```

```powershell
npm run dev
```

7. Abrir http://localhost:5173.

**Alternativa:** `.claude/launch.json` define las configuraciones `api` (puerto 8000) y `web`
(puerto 5173) para arrancarlas desde Claude Code sin escribir los comandos.

Si cambia el modelo (reentrena), reinicie la API: los modelos se cargan al arrancar.

## Variables de entorno

| Variable | Efecto |
|---|---|
| `EMI_FUENTES` | Carpeta de las fuentes originales para `app.preparacion` (si no se pasa argumento). |
| `EMI_REGISTRO` | Ruta del CSV del registro de decisiones (por defecto `datos\registro\decisiones.csv`). Útil para un registro temporal en la demo. |
| `EMI_MODELOS` | Carpeta de los modelos entrenados (por defecto `datos\modelos`). Solo quien entrena debe poder escribirla: `joblib` carga pickles. |
| `EMI_ESTIMADOR_VIAJE` | `formula`: siempre valle × factor (use esta opción para la demo de criterios sin IA). `modelo`: fuerza el modelo IA si está cargado (todos los códigos, rotulado «forzado»). `auto` (por defecto): usa el modelo solo si está activo y solo en los códigos donde mejora a la fórmula. Un valor desconocido usa la fórmula y deja un aviso en el log. |

## Estructura

```
backend/            API FastAPI y motor (app/), pruebas (tests/), requirements.txt, README.md
frontend/           React + Vite + TypeScript (src/), README.md
datos/entrada/      CSV derivados de las fuentes (UTF-8, coma, punto decimal)
datos/registro/     decisiones.csv (se crea al primer POST)
datos/resultados/   banco_<politica>.csv y banco_<politica>_resumen.csv
datos/modelos/      viaje.joblib, duracion.joblib, metricas.json
presentacion/       guion_demo.md
.claude/launch.json configuraciones de arranque
```

- **En git**: código, `datos/entrada` y `datos/resultados`.
- **Fuera de git** (`.gitignore`): `.venv`, `node_modules`, `frontend/dist`, `datos/modelos/` y
  `datos/registro/*.csv` (se regeneran).
- **Las fuentes originales nunca se modifican**: solo se leen; todo lo derivado va a `datos/`.
- Los códigos de clasificación (`01`, `02`, `07`, `03`, `06`) y los identificadores se tratan siempre como texto.
  Un dato desconocido es vacío, nunca 0.

## Pruebas

```powershell
.\.venv\Scripts\python.exe -m pytest backend/tests
```

```powershell
cd frontend
npm test
```

Resultado actual (verificado): **296 pruebas de backend** y **175 de frontend** pasan. El
entrenamiento completo es una prueba lenta (`-m lenta`) que se omite por defecto (1 deseleccionada).
Las pruebas de la API usan un registro temporal y la fórmula de viaje. También existen
`npm run lint` y `npm run build`.

## Reglas implementadas

Objetivo = minutos desde la solicitud hasta la llegada de la primera móvil; llegar exactamente
al objetivo cumple.

| Código | Clasificación | Objetivo | TAM | TAB | VMD |
|---|---|---:|---|---|---|
| `01` | Emergencia | 15 min | preferida | permitida | solo estabilización (R04) |
| `02` | Urgencia | 20 min | permitida | preferida | solo estabilización (R04) |
| `07` | Priorizado | 45 min | no recomendada | permitida si hay posible traslado; si no, no recomendada | preferida |
| `03` | Consulta | 90 min | no permitida | no recomendada | preferida |
| `06` | Consulta banal | 180 min | no permitida | no permitida | preferida |

| Regla | Qué hace en el motor |
|---|---|
| R01 | Cola por prioridad del código (01, 02, 07, 03, 06) y, a igual prioridad, por orden de llegada. |
| R02 | En 01/02, meta de pasar a despacho en 120 s o menos. En el caso por escenario se mide con los segundos reales de la persona (`cumple_r02` en el detalle del registro; el cronómetro avisa «R02: más de 2 min»); en la simulación, con el reloj simulado. |
| R03 | Solo las ambulancias (TAM/TAB) trasladan; con necesidad de traslado se descartan las VMD. |
| R04 | En 01/02, si ninguna ambulancia viable cumple el objetivo y una VMD llega al menos 12 min antes que la primera ambulancia, propone un plan de dos móviles (VMD para estabilización y ambulancia para atención y traslado) en una sola alternativa y una sola fila del registro. |
| R05 | Se descartan móviles inactivas o fuera de servicio. |
| R06 | Una móvil en ruta con servicio 03/06 puede desviarse a una solicitud 01/02; su servicio vuelve a la cola (en la simulación). |
| R07 | Se usa el código vigente: la última reclasificación conocida en el instante de decisión. |
| D02 | Si dos alternativas difieren en menos de 3 min (3 exactos no cuentan), prefiere la de menor costo. |
| D03 | Advierte si quedarían sin ambulancia a 20 min o menos zonas de demanda alta. |
| D04 | En empate, carga histórica conocida antes que desconocida, y luego identificador. |
| D06 | Marca posible traslado (motivos «Caídas» o «Trauma craneal»; discriminadores de deformidad/dolor moderado en extremidad o deshidratación). |
| D07 | Con un 01 atendido por una TAB, sugiere aparte una VMD como apoyo médico. |
| D08 | Advierte que la liberación de una móvil en traslado es incierta (posible retención de camilla). |

D01 y D05 no tienen una etiqueta propia en el código del motor, por eso no se listan.

## Cálculo de llegada y costo

- **Viaje**: `tiempo_valle_min × factor_trafico` de la hora de salida (el factor se aplica una sola
  vez), o la estimación del modelo IA donde esté activo.
- **Llegada desde la solicitud** = tiempo transcurrido + espera hasta la liberación (si la móvil
  está ocupada) + viaje. Si la liberación es desconocida, la llegada es indeterminada y se descarta.
- **Costo de ida** = `distancia_km × costo_km + (viaje_min / 60) × costo_hora`. En R04 se suman las
  dos móviles. Es un costo ficticio (en pesos). La tarjeta muestra las tarifas usadas («tarifa
  $X/km · $Y/h»; la API devuelve `costo_km` y `costo_hora` por asignación).
- **Compatibilidad visible** (solo ASISTIDA): cada móvil de una alternativa lleva su preferencia
  (Preferida, Permitida, No recomendada, Solo estabilización) y el encabezado marca «Posible traslado»
  (D06). En MANUAL no se muestra nada de esto para no revelar el ranking.

## Banco de 14 escenarios

El banco reproduce los 14 escenarios (58 solicitudes, 64 puntos de decisión) y compara las
decisiones de referencia con las del motor, siempre con la fórmula de viaje (reproducible).
Resumen real de `GET /api/banco/resumen?politica=referencia`:

| Medida | Referencia | Motor |
|---|---:|---:|
| Solicitudes que cumplen el objetivo | 47 de 58 | 49 de 58 |
| No atendidas | 1 de 58 | 1 de 58 |
| Llegada media de la primera móvil | 21,4 min | 19,1 min |
| Km de ida (total) | 306,5 | 263,2 |
| Costo de ida (total) | 2.701.886 | 2.245.794 |
| Puntos con la misma elección | 29 de 64 | |

Más un caso de traslado aparte (1 solicitud, cumple en ambos). Son **estimaciones sobre datos
ficticios**: la referencia es la decisión del despachador sobre su propio estado, no una verdad
operativa, y no se afirma ahorro real. Para regenerarlo, desde `backend`:
`..\.venv\Scripts\python.exe -m app.banco --politica referencia`.

## IA local

La IA **solo estima dos cantidades** (tiempo de viaje y duración operativa); nunca clasifica,
no cambia la elegibilidad ni los roles, y no decide. Random Forest de scikit-learn, entrenado en
el equipo con datos ficticios. Validación **temporal**: corte **2026-04-23** (entrena con fechas
anteriores, valida con las posteriores).

**Viaje** (n entrenamiento 8.016, n validación 1.806 participaciones), MAE en minutos:

| Medida | MAE |
|---|---:|
| Híbrido (modelo en 01/02, fórmula en el resto; el que se usa) | 2,32 |
| Modelo puro | 2,37 |
| Fórmula valle × factor | 3,71 |
| Referencia fuerte (mediana del cociente observado/fórmula por código, × fórmula) | 2,37 |

| Código | n | Híbrido | Fórmula | Mediana del cociente | Usa IA |
|---|---:|---:|---:|---:|---|
| 01 | 122 | 2,00 | 7,56 | 2,35 | sí |
| 02 | 274 | 1,71 | 8,39 | 1,84 | sí |
| 07 | 472 | 2,57 | 2,57 | 2,58 | no |
| 03 | 699 | 2,42 | 2,42 | 2,42 | no |
| 06 | 239 | 2,38 | 2,38 | 2,39 | no |

El modelo se aplica solo en 01/02 (grupo «urgente»), donde la validación interna lo muestra mejor
que la fórmula (1,69 frente a 8,24 min); en 07/03/06 no la mejora (2,89 frente a 2,82) y se usa la
fórmula. **Honestidad**: el bosque gana por poco (2,32 frente a 2,37) a una tabla simple de cociente
por código; casi toda la mejora frente a la fórmula viene de corregir el cociente en 01/02.

**Duración operativa** (mismo corte y mismas n): MAE del modelo 13,53 min frente a 13,31 de la
mediana por (tipo, código). **Está inactiva**: no mejora la referencia en la validación temporal
(-1,65 %), así que el turno usa la mediana histórica. Es la conclusión honesta con estos datos.

Rótulo que acompaña a todo: «Entrenado con datos ficticios; métricas de validación temporal; no
son resultados productivos». El estimador puede cambiar qué regla aplica (R04, D02, cumplimiento)
y el costo; nunca sus umbrales, la elegibilidad ni los roles. La reconstrucción del pasado del
escenario usa siempre la fórmula; el modelo solo evalúa el punto actual.

Ejemplo visible: en ESC-02-S01 la fórmula da 24,5 min (15,3 × 1,60) y el modelo 14,1 min para la
misma móvil: con el modelo la alternativa cumple el objetivo de 20 min y con la fórmula lo excedía.
La tarjeta lo dice («Con la fórmula: llegada 25,5 min (excede en 5,5 min)»). Para ver el pasado
sin IA (p. ej. para demostrar criterios), arranque la API con `EMI_ESTIMADOR_VIAJE=formula`.

## Límites declarados

Lo que esta demo **no** garantiza y conviene decir antes de que alguien lo interprete de más.

**IA**
- La IA **solo estima** (tiempo de viaje y, si estuviera activa, duración operativa); no clasifica, no decide, no cambia la elegibilidad ni los roles. La **duración operativa está inactiva**: no mejoró la referencia en validación, así que el turno usa la mediana histórica (supuesto).
- **El modelo cambia resultados en 01/02**: por ejemplo ESC-02-S01 pasa de 24,5 min (fórmula) a 14,1 min (modelo) y **pasa a cumplir** el objetivo de 20 min. Por eso la tarjeta muestra, cuando decide el modelo, «Con la fórmula: llegada X min (cumple / excede en Y)», y la revisión evalúa la referencia con el mismo estimador.
- Las métricas del modelo vienen de datos ficticios con validación temporal: no son resultados productivos y **no prueban ahorro real**.
- La carpeta de modelos es **de confianza**: `joblib` carga pickles. Solo quien entrena debe poder escribirla (se verifica el sha256, que no protege si también se altera `metricas.json`).

**Datos y mapa**
- Datos **ficticios**; el tráfico es un **factor horario simulado**, no tráfico en vivo; las ubicaciones son **centroides de zona** (tiempos y distancias entre zonas, no por calle).
- El **mapa requiere internet** (teselas de OpenStreetMap); sin conexión se ve sin fondo y la flota sigue en las tablas.
- Costos en pesos ficticios; la línea base del archivo 07 se muestra aparte y no afirma ahorro real.

**Simulación de turno**
- **Sintética y en memoria**: las llamadas se muestrean del histórico ficticio; se pierde al reiniciar la API (máximo 20 turnos). **200 llamadas en 4 h son ≈4× el histórico** de la franja (escenario de estrés configurable de 1 a 400).
- **R06 aproximado**: la móvil desviada parte desde su zona de origen. Las móviles **RETORNANDO** de la foto se modelan como disponibles desde el minuto 0.
- **R02 del turno** se mide con el **reloj simulado** (paso de 1 a 15 min), no con los segundos de decisión de la persona. En el caso por escenario sí se mide con los segundos reales (≤ 120 s) y se guarda `cumple_r02`.
- **El tiempo de decisión no se suma a la llegada**: el reloj del turno está detenido mientras se decide y el caso por escenario evalúa la llegada en el instante del punto.
- **Despachador simulado (opcional, por defecto en el formulario)**: al crear el turno se elige quién decide, «Automático (simulado)» o «Persona». Con el automático, al reproducir el turno se van tomando decisiones solas: cuando está libre toma la primera llamada de la cola (R01) que tenga alguna alternativa (nunca se salta a una más grave por esperar), decide durante `segundos_por_decision` segundos simulados (10 a 600, por defecto 60) y **elige la alternativa n.º 1** (incluido un plan R04) al terminar ese tiempo, que cuenta en la espera hasta la asignación y en R02. Sin móviles elegibles deja la llamada pendiente («Sin móviles elegibles en este momento (despachador simulado)») solo en memoria (no se guarda en el registro) y la vuelve a mirar cuando llega una llamada, una móvil queda libre o pasan 3 min simulados. Es un **actor simulado dentro de una simulación sintética**: no clasifica ni decide sobre pacientes reales, **no es una decisión humana** y la interfaz lo rotula («Despachador simulado: elige la recomendación n.º 1 del motor; no es una decisión humana»). Es determinista (misma semilla y mismos pasos, mismas decisiones). La persona puede pausar, abrir una llamada y decidirla (queda como ASISTIDA/MANUAL; el simulado no toca una llamada abierta) y cambiar de modo en caliente con «Automático / Persona».
- **Cómo se registra**: las decisiones del simulado se guardan en el mismo CSV (esquema v2, sin columnas nuevas) con `origen=SIMULACION`, `modalidad=AUTOMATICA`, `id_sesion=AUTO-<id_turno>` (los identificadores que empiezan por `AUTO-` están reservados y la API los rechaza a las personas), `segundos_decision` = el tiempo simulado configurado, `fue_sugerida=True`, posición 1 y la advertencia «decisión del despachador simulado». En Indicadores se pueden filtrar (modalidad AUTOMATICA) y **no entran** en la mediana de segundos de decisión (que es de personas), en las barras por modalidad ni en la comparación con la referencia; el resto de secciones las incluye si el filtro lo permite (p. ej. cumplimiento por clase, km y costo).

**Registro y ensayos**
- **Sin precarga**: el registro empieza vacío. Al abrir una solicitud posterior de un escenario, el estado parte de las decisiones de **referencia** de las anteriores («el pasado del escenario ya ocurrió»): **decida en orden** para que ese pasado coincida con su ensayo. El documento de contexto pedía 30 decisiones precargadas y que un R04 llevara el registro de 30 a 31 filas; como se decidió no precargar, ese criterio se verifica en su forma general: con N filas previas, confirmar un R04 deja N+1 filas y 2 participaciones expandibles (comprobado con N = 30).
- **La referencia está en archivos versionados** (`datos/entrada`, `datos/resultados`): solo la interfaz y la API la ocultan antes de decidir; no es un secreto frente a quien lea el repositorio.
- Las métricas son de **datos ficticios**: comparan ensayos y reglas, no demuestran un ahorro operativo real.

**Operación**
- **Un solo worker**, **sin autenticación** y **CSV local sin control de acceso** (el candado entre procesos es solo de último recurso).
- **Aviso sobre el modo red / túnel**: si se expone la demo fuera de su equipo (modo red local o túnel público), **cualquiera con el enlace puede escribir en el registro y crear turnos**, porque no hay autenticación. Úselo solo de forma temporal y ciérrelo al terminar.
- **Power BI fue sustituido** por la pestaña Indicadores (gráficas propias).

## Historial por fases

| Fase | Contenido |
|---|---|
| F0 y F1 | Base del proyecto y preparación de datos derivados desde las fuentes. |
| F2 | Motor de reglas de despacho (R01–R07, D02–D08). |
| F3 | Banco de reproducción de los 14 escenarios. |
| F4 | Registro de decisiones (CSV, idempotente) y API. |
| F5 | Pantalla del caso por escenario; cierra el MVP. |
| F6 | Simulación sintética de turno. |
| F7 | IA local con Random Forest (viaje y duración operativa). |
| F8 | Pestaña Indicadores con gráficas propias (reemplaza a Power BI). |
| Auditoría final | Compatibilidad y tarifas visibles, resultado con la fórmula, R02 en el caso, comparación de ensayos por sesión, sin marcas, mapa en español, carga diferida e Indicadores. |
| Documentación | Este README y el guion de la demo (`presentacion/guion_demo.md`). |

Más detalle: `backend/README.md` (API, registro, simulación, IA) y `frontend/README.md` (vistas,
accesibilidad, gráficas).
