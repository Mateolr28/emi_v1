# Torre de despacho: frontend

Interfaz web (React + Vite + TypeScript) de la **demo académica con datos ficticios**: una
torre de despacho que recomienda móviles, mientras la persona decide. Todo el texto de la
interfaz está en español y la barra superior lleva el rótulo «Demo académica con datos ficticios».

## Requisitos

- Node.js reciente y `npm`.
- La API del backend en marcha (Python, FastAPI) en `http://127.0.0.1:8000`.
- **Internet para el mapa**: las teselas del mapa base vienen de OpenStreetMap
  (`tile.openstreetmap.org`). Sin conexión la aplicación funciona, pero el mapa se ve sin fondo;
  la misma información está en las tablas de flota. Es el único servicio externo.

## Arranque

1. API (desde la raíz del repositorio, con el entorno `.venv`):

   ```powershell
   .\.venv\Scripts\python.exe -m uvicorn app.api:app --app-dir backend --port 8000
   ```

   Use un solo worker. Más detalles en `backend/README.md`.

2. Web (desde `frontend/`):

   ```powershell
   npm install
   npm run dev
   ```

   Abre `http://localhost:5173`. El puerto es fijo (`strictPort`): si está ocupado, Vite falla
   en lugar de elegir otro, porque el CORS de la API solo admite el 5173.

### Proxy

En desarrollo, Vite reenvía `/api` a `http://127.0.0.1:8000` (ver `vite.config.ts`), así que el
frontend usa rutas relativas (`/api/...`). Para otro puerto de la API, cambie el proxy.

## Pruebas y comprobaciones

```powershell
npm test        # Vitest + Testing Library (jsdom), con fetch y mapa simulados
npm run lint    # Oxlint
npm run build   # tsc -b y compilación de producción
```

## Notas de comportamiento

- **Sesión**: cada pestaña tiene un `id_sesion` (sessionStorage) y una marca en `window.name`
  para no compartirlo con una pestaña duplicada. Las decisiones de la sesión se guardan también
  en sessionStorage: permiten reabrir un punto ya decidido en solo lectura y reintentar un envío
  incierto tras recargar.
- **Envío de la decisión**: si no se sabe si el servidor guardó (sin conexión, tiempo agotado,
  5xx), solo se permite «Reintentar» con el cuerpo idéntico; el servidor es idempotente.
- **Modalidad**: solo se cambia desde la cola, sin caso abierto.

## Simulación de turno (F6)

La barra superior tiene dos vistas: «Caso por escenario» y «Simulación de turno».

- **Inicio**: foto (`ESC-02` jueves 18:00 o `ESC-04` sábado 21:00), número de llamadas (1..400,
  200 por defecto: unas 4 veces el histórico de la franja, escenario de estrés) y semilla
  (aleatoria por defecto, mostrada y editable; la misma semilla reproduce el turno).
  El `id_turno` se guarda en sessionStorage; si el servidor se reinició (404) se vuelve al
  formulario con el mensaje del servidor.
- **Despachador**: el formulario ofrece «Despachador: Automático (simulado) / Persona» (automático por
  defecto, con su explicación) y los «Segundos por decisión» (10 a 600, 60 por defecto); `POST /api/turnos`
  recibe `despachador` y `segundos_por_decision`. Con el automático, «Reproducir» hace que el
  despachador simulado vaya decidiendo (elige la recomendación n.º 1 del motor): la cola baja, las
  móviles cambian de estado y el panel derecho muestra «Últimas decisiones» (`DecisionesRecientes`:
  minuto, llamada, código, móvil(es), llegada, cumple/excede, «Simulado»/«Persona»; la más reciente
  arriba, con una animación suave de entrada que respeta `prefers-reduced-motion`). Rótulo visible:
  «Despachador simulado: elige la recomendación n.º 1 del motor; no es una decisión humana». Los
  botones «Automático / Persona» de la barra cambian el modo en caliente (`POST .../despachador`) y
  los botones 1× / 2× / 5× (con `title` y `aria-label` «N minutos simulados cada 2 segundos») fijan los
  minutos simulados por tick. Abrir una llamada pausa la reproducción y el simulado no la toca (el
  avance lleva `llamadas_abiertas`). Un servidor antiguo sin estos campos se trata como «persona» y, si
  se pidió el automático, se muestra un aviso. Durante un avance los botones de la cola no se
  deshabilitan (`aria-disabled`, para que el foco no salte al cuerpo en cada tick): un clic pausa la
  reproducción y guarda la intención; al terminar el avance se abre la llamada si sigue en la cola o se
  anuncia «La T0xx ya la tomó el despachador simulado». El anuncio periódico para lectores de pantalla
  incluye «N decisiones del despachador simulado».
- **Reloj**: `+1`, `+5`, `+15 min` y «Reproducir» (1 min cada 2 s a 1×). El reloj NO avanza mientras hay
  una llamada abierta; al abrir una, la reproducción se pausa sola. Una llamada a la vez.
- **Decisión**: reutiliza el panel del caso (`PanelDecision`, `useEnvioDecision`); envía
  `id_llamada` a `POST /api/turnos/{id}/decisiones`, sin revisión de referencia. Un 5xx deja el
  resultado incierto y solo permite «Reintentar» con el cuerpo idéntico (en memoria). Tras guardar,
  el estado devuelto reemplaza al del turno y la llamada se cierra.
- **Filtros**: por tipo, por estado (disponible/retornando, en ruta, atención/traslado, fuera de
  servicio) y por código; afectan al mapa y a la tabla de flota (el código, solo a los puntos de la
  cola en el mapa).
- **Concurrencia**: el estado trae `version`. El avance envía `desde_version` y la decisión
  `version_vista` (la de la llamada abierta). Si el turno cambió, el avance relee el turno; la
  decisión queda en un estado terminal con «Reabrir llamada» (intento nuevo: otro `id_decision` y
  cronómetro nuevo). Son terminales también `LLAMADA_NO_EN_COLA`, `LLAMADA_YA_DESPACHADA`,
  `TURNO_TERMINADO`; `TURNO_NO_EXISTE` vuelve al formulario. `ControladorEnvio` acepta un
  `clasificar` opcional (por `codigo` del servidor); sin código se mantiene la clasificación por texto.
- **Turno terminado**: la cola se bloquea, el panel derecho dice «Turno terminado: estas son las
  métricas finales» y las métricas quedan visibles. La cola también se bloquea mientras un avance
  está en vuelo.
- **Métricas**: «n/den (pct)» con las pendientes vencidas en el denominador; R02 «n/den»; la espera
  a asignación (despachadas) y la espera actual (pendientes) van en columnas separadas.
- **Accesibilidad**: una sola región viva con el avance (cada 15 min simulados y al terminar), el
  anuncio inicial «Turno iniciado…» no se pisa y los cambios de filtro se anuncian al cambiarlos;
  el contador de filtros no es región viva.
- **Código**: `useTurno` (ciclo de vida y avance) y `useReproduccion` (temporizador) salen de
  `TurnoVista`. Cada llamada del mapa tiene su propio ícono (un nodo DOM por marcador).
- **Disposición** (≥1280 px): métricas con resumen y ocupación a la izquierda y la tabla por código a
  la derecha; columnas `300px / 1fr / 420px`; filtros en una fila con desplazamiento horizontal; mapa
  de altura `clamp(360px, 52vh, 600px)`.

## IA local (F7)

- **Insignia «IA»** (`InsigniaIA`): junto al viaje en las tarjetas de alternativa y en las tablas de
  elegibles (columna «Viaje») cuando `estimador_viaje === "modelo"`; el tooltip (y un texto para
  lectores de pantalla) dice «Viaje estimado por modelo IA; fórmula: X min». Sin el campo (API
  anterior) o con `formula` no se muestra nada.
- **Fórmula visible** (`FormulaVisible`): en las tarjetas, junto al viaje estimado por el modelo, «(fórmula X min)»
  en pequeño además del tooltip.
- **Panel «Modelos IA»** (`PanelModelos`): botón en la barra superior que abre un diálogo modal (se cierra
  con «Cerrar», Escape o clic fuera). El foco queda atrapado dentro (Tab y Mayús+Tab), el resto de la página
  queda `inert` mientras está abierto y al cerrar el foco vuelve al botón que lo abrió. Muestra, por modelo,
  activo/inactivo y motivo, fecha de corte, n de entrenamiento y validación (en «participaciones»), el MAE del
  modelo (en el viaje, el del híbrido que se usa) frente a la referencia, el MAE del modelo puro y de la
  mediana del cociente por código, la mejora, el id del modelo y el rótulo «Entrenado con datos ficticios;
  métricas de validación temporal; no son resultados productivos». Para el viaje añade qué segmentos de código
  usan IA y cuáles la fórmula (con la evidencia de la validación interna) y una tabla compacta por código
  (modelo frente a fórmula). También dice: «El estimador puede cambiar qué regla aplica (R04, D02,
  cumplimiento) y el costo; nunca sus umbrales, la elegibilidad ni los roles.» Lee `GET /api/modelos`. Sin
  gráficas (están en «Indicadores», F8).
- **Revisión honesta** (`RevisionVista`): la evaluación de la referencia dice, según `evaluacion.estimador_viaje`,
  «Evaluada con el motor: viaje por modelo IA X min (fórmula Y min)» con la insignia IA, o «…viaje con la
  fórmula X min»; y siempre «La hoja histórica se calculó con la fórmula valle × factor.»


## Indicadores y gráficas (F8)

Tercera pestaña «Indicadores» (reemplaza al tablero externo). Solo lectura de la API. Cambiar de vista (a «Indicadores»
o desde ella) se bloquea con un envío en curso o sin confirmar, con un caso abierto o con una llamada abierta; cada
pestaña bloqueada explica el motivo en su `title`. Lleva siempre «Demo académica con datos ficticios».

- **Carga**: al abrir la vista y con el botón «Actualizar» (manual, con la hora de la última carga; «(con errores)» si
  alguna fuente falló). Al recargar se conserva lo anterior a opacidad reducida. Fuentes: `GET /api/decisiones`,
  `/api/banco/resumen?politica=referencia`, `/api/indicadores`, `/api/modelos`; cada una falla por separado y, si una
  recarga falla, conserva sus datos anteriores con un aviso. Cada decisión se valida (campos mínimos) y las inválidas se
  descartan con un aviso discreto. La sección 5b lee además `GET /api/decisiones/comparacion` (solo al abrirla).
- **Filtros** (una fila arriba): escenario, código de clasificación, modalidad y origen; afectan solo a las secciones 1 a 4. La
  modalidad arranca en «Humanas (ASISTIDA y MANUAL)» (los ensayos 1 a 4 muestran solo decisiones de personas); «Todos» suma las del
  despachador simulado y «AUTOMATICA» las muestra solas, y una frase bajo los filtros dice qué se está mostrando. Sin
  decisiones: «Aún no hay decisiones registradas…».
- **Secciones** (un componente por sección en `src/componentes/Seccion*.tsx`, un solo `h2` cada una): 1 Ensayos
  (cifras: total, mediana de las decisiones HUMANAS (las de modalidad AUTOMATICA, del despachador simulado, se excluyen de la mediana, de las barras por modalidad y de la comparación con la referencia; el filtro de modalidad las incluye y la sección lo aclara), un tile de decisiones AUTOMATICA, 2 tiles por modalidad y «R02 (≤2 min) en 01/02: n/den», solo decisiones de origen CASO con móvil asignada; las de turno se excluyen porque su R02 usa el reloj simulado); 2 Primera llegada y cumplimiento por clase («n/den (pct)»; den =
  decisiones medibles, es decir con `cumple` verdadero o falso: puntos, mediana y tabla usan solo esas; las PENDIENTE y
  las no medibles, como el «punto posterior de ambulancia (orden 2)», van aparte; la llegada se dibuja como % del
  objetivo de la clase y cada fila dice n, cumplen/medidas, mediana, mín y máx); 3 Planes R04 (primera llegada de la VMD
  y ambulancia por separado, contra el objetivo, con `r04_en_condiciones`; si el plan se registró en dos pasos se
  empareja por sesión y solicitud; se grafican los 40 más recientes y la tabla trae todos); 4 Km y costo de ida (se
  suma `km_total`/`costo_total` de cada decisión una sola vez; nunca desde las participaciones por móvil); 5 Comparación
  con la referencia (banco; plegada por defecto, con su aviso visible; no se dibuja hasta abrirla; Total separado con
  un divisor y excluido de km y costo por su escala distinta; no atendidas y bloque de traslado); 6 Línea base ficticia
  (archivo 07, bloque separado y rotulado; no afirma ahorro real; el P90 se compara con la meta del KPI, la marca
  principal, y el objetivo de la clase, marca secundaria discontinua; metas leídas de `/api/indicadores` si el texto se
  interpreta sin ambigüedad —`≤ 20`, `≥ 90 % en 01 y 02`— y, si no, constantes del archivo 07: KPI-01 ≤ 20 min,
  KPI-02 ≤ 30 min, KPI-03 ≥ 90 %); 5b Sus ensayos frente a la referencia (`SeccionComparacion`: plegada, pide `/api/decisiones/comparacion?id_sesion=` con el id de la pestaña solo al abrirla y al «Actualizar»; cifra «Misma móvil», una gráfica por métrica con un eje —llegada, km, costo y cumplimiento— con denominadores visibles y una tabla punto por punto; solo puntos que la sesión decidió); 7 Modelos IA (MAE en minutos por código). La sección 2 añade «n decisiones con viaje estimado por IA» (lee `detalle[].estimador_viaje`). La vista se carga con `React.lazy` (chunk aparte: el bundle principal baja de 500 kB).
- **Formato es-CO** (`src/formato.ts`): coma decimal, «25,7 %», miles con punto. Los textos libres de los KPI
  (`meta_referencia`, `linea_base_ficticia`) pasan por `textoEsCO` (no toca rangos ni códigos como «01») y `valorKpi`
  pega la unidad del KPI cuando el texto es un número; el texto original queda en el `title` de la celda.
- **Gráficas** (`src/graficas/`): componentes HTML/CSS propios, sin librerías: `BarrasH` (barras simples o agrupadas),
  `Puntos` (tira de puntos y pesas), `TablaDatos`, `Tarjeta` (título, lectura, denominadores, leyenda, tooltip, «Ver
  tabla»). Un solo eje por gráfica (por construcción), barras de 14 px con extremo de 4 px, 2 px entre series, puntos
  algo transparentes con un desplazamiento vertical determinista en las tiras. Tooltip con ratón y foco, acotado dentro
  de la tarjeta (Escape lo cierra); el del punto no lo pisa el de la fila. Tabla derivada de los mismos datos. Accesible:
  texto alternativo una sola vez (`hidden`, por `aria-describedby`), una sola parada de tabulador por gráfica (tabindex
  itinerante: flechas arriba/abajo, Inicio y Fin entre filas).
- **Paleta** (`src/paleta.ts`, solo modo claro, superficie #ffffff): el color sigue a la entidad (ASISTIDA azul,
  MANUAL naranja, despachador aqua, motor violeta, primera llegada magenta, ambulancia verde, fórmula amarillo,
  modelo IA magenta). Serie única (`unica(nombre)`): violeta, la ranura 7, porque un gris neutro no pasa el piso de croma
  del validador y el azul es de ASISTIDA; solo comparte color con Motor, que aparece únicamente en la sección 5 con su
  propia leyenda. La ranura 8 (rojo) no se usa por parecerse a un estado.
- **Validación de la paleta** (`node validate_palette.js "<hex>" --mode light --surface "#ffffff"`):
  - Las 8 ranuras en orden: lightness band PASS, chroma floor PASS, CVD adyacente PASS (peor `#eda100`↔`#1baf7a`
    ΔE 9,1), normal-vision floor PASS (peor `#e87ba4`↔`#eda100` ΔE 19,6), contraste frente a #ffffff WARN para aqua
    (2,82), amarillo (2,17) y magenta (2,69): se compensa con valores visibles y «Ver tabla».
  - Parejas que se dibujan juntas: ASISTIDA/MANUAL PASS (ΔE 33,6); despachador/motor `#1baf7a`,`#6250d6` PASS (ΔE 32,8);
    primera llegada/ambulancia `#e87ba4`,`#008300` PASS (ΔE 35,9); fórmula/modelo IA `#eda100`,`#e87ba4` PASS (ΔE 19,6;
    CVD 16,3). Serie única `#6250d6`: banda, croma y contraste PASS.
- **Agregaciones puras** en `src/indicadores.ts` (probadas en `src/pruebas/indicadores.test.ts`).

## Auditoría final: lo que cambia en la interfaz

- **Compatibilidad visible (solo ASISTIDA)**: `TarjetaAlternativa` rotula cada móvil «Preferida», «Permitida», «No recomendada» o «Solo estabilización» (`preferencia`, declarada en `tipos.ts`) y `EncabezadoCaso` muestra «Posible traslado» si `posible_traslado`. En MANUAL no se muestra nada de esto (no se revela el ranking).
- **Tarifas**: «tarifa $1.800/km · $32.000/h» por móvil (`costo_km`, `costo_hora`; formato es-CO).
- **Resultado con la fórmula**: si `estimador_viaje === 'modelo'`, la tarjeta añade «Con la fórmula: llegada X min (cumple / excede en Y)» con `llegada_formula_min` y `cumple_formula` calculados por el backend.
- **R02 en el cronómetro**: en el caso por escenario con código 01/02 el cronómetro muestra «R02: más de 2 min» (texto, icono y color) al pasar de 120 s y lo conserva al congelarse. No aplica a la simulación de turno (reloj simulado).
- **Sin marcas**: «Código de clasificación» y «clase» en lugar de «EMI»; una prueba busca «EMI» y «Falck» en el render de las vistas principales.
- **Mapa en español** (`ControlesMapa`): zoom «Acercar»/«Alejar», sin el prefijo «Leaflet» y atribución «© colaboradores de OpenStreetMap» con enlace a https://www.openstreetmap.org/copyright; la nota del mapa aclara que el tráfico es un factor horario ficticio.
- **Duración operativa** del turno: el rótulo del servidor dice «mediana histórica (supuesto; el modelo IA no mejoró la referencia)».
- **Pruebas**: `src/pruebas/auditoria.test.tsx` (incluye el caso sin alternativas: aviso y dejar pendiente con motivo).

## Límites declarados
La lista completa está en el `README.md` de la raíz. Para quien use la interfaz: demo con datos ficticios; la IA solo estima y puede cambiar resultados en 01/02 (se muestra el resultado con la fórmula); el tráfico es un factor horario simulado y las posiciones son centroides; el mapa necesita internet; el turno es sintético y en memoria (R02 con reloj simulado, 200 llamadas ≈ 4× el histórico); no hay precarga y, al abrir una solicitud posterior, el estado parte de la referencia de las anteriores (decida en orden); un solo worker, sin autenticación; las métricas no prueban ahorro real.
