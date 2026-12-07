# RERA Intelligence web app

The Next.js frontend is configured to call the FastAPI backend at
`http://127.0.0.1:8000` by default. Override this with
`NEXT_PUBLIC_API_BASE_URL` in `.env.local`.

From the repository root, start the app in Windows PowerShell:

```powershell
cd apps\web
npm ci
if (-not (Test-Path .env.local)) { Copy-Item .env.example .env.local }
npm run dev
```

See the root [README](../../README.md) for backend startup, Supabase setup, and
the current mock-data limitations.
