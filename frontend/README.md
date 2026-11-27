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
- **Reloj**: `+1`, `+5`, `+15 min` y «Reproducir» (1 min cada 2 s). El reloj NO avanza mientras hay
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
  gráficas (llegan en F8).
- **Revisión honesta** (`RevisionVista`): la evaluación de la referencia dice, según `evaluacion.estimador_viaje`,
  «Evaluada con el motor: viaje por modelo IA X min (fórmula Y min)» con la insignia IA, o «…viaje con la
  fórmula X min»; y siempre «La hoja histórica se calculó con la fórmula valle × factor.»
