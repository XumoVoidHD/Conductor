# Frontend (Vite + React)

Dashboard built with **Vite 7**, **React 19**, **TypeScript**, **React Router v7**, **Tailwind CSS 3**, and **TanStack Query**.

```bash
npm ci
npm run dev      # http://127.0.0.1:5500 (proxies /api → http://127.0.0.1:8000)
npm run build    # tsc --noEmit && vite build → dist/
```

**Local dev:** `vite.config.ts` proxies `/api` (HTTP and WebSockets) to `http://127.0.0.1:8000`, so no CORS setup is needed while developing. Ensure a backend instance is listening on port `8000`.

**Docker / production:** `frontend/Dockerfile` builds with `VITE_API_BASE=""` by default so the compiled app uses same-origin relative `/api` URLs. `frontend/nginx.conf` listens on `:5500`, proxies `/api/` to `http://backend:8000`, and serves `/index.html` for client-side routes. Set `VITE_API_BASE` at build time (see `.env.example`) only when hosting the static bundle on a different origin from the API.

Full frontend developer docs: [Frontend (Vite + React)](../docs/developers/frontend.md).
