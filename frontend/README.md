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
