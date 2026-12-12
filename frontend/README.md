# AI Tech Consultant Frontend

React + Vite + TypeScript dashboard integrating the three independent backend modules:
- **Knowledge Brain** (`http://localhost:8001`)
- **Inbox Agent** (`http://localhost:8002`)
- **Meeting-to-Scope** (`http://localhost:8003`)

## Environment Variables

Configure optional overrides in `frontend/.env.local` (defaults shown below):

```env
VITE_KNOWLEDGE_BRAIN_API_URL=http://localhost:8001
VITE_INBOX_AGENT_API_URL=http://localhost:8002
VITE_MEETING_TO_SCOPE_API_URL=http://localhost:8003
```

## Setup & Commands

Install dependencies and start the development server from `frontend/` (or via `--prefix frontend`):

```powershell
cd frontend
npm install
npm run dev
```

Build and type-check production bundle:

```powershell
npm run build
```

## Running the Backend Services

Start the three backend APIs in separate terminals before using live UI features:

```powershell
# Terminal 1 — Knowledge Brain
cd knowledge-brain
uvicorn app.main:app --host 127.0.0.1 --port 8001

# Terminal 2 — Inbox Agent
cd inbox-agent
npm run build
node dist/index.js

# Terminal 3 — Meeting-to-Scope
cd meeting-to-scope
uvicorn app.main:app --host 127.0.0.1 --port 8003
```
