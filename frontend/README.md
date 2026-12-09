# Frontend — AI Knowledge Radar

React + Vite + TypeScript discovery feed UI.

## Setup

```bash
cd frontend
npm install
cp ../.env.example .env.local   # or ensure VITE_API_URL=http://localhost:8000
```

## Run

Start the backend first, then:

```bash
npm run dev
```

Open http://localhost:5173

Use **Refresh sources** on the home page to collect items (requires backend + Mongo). Opening a card generates its summary (loading state, then the explanation) and shows a **Chat with this post** pane.

## Test

```bash
npm test
npm run lint
npm run build   # tsc typecheck + Vite build
```

## Layout

```text
src/
  api/           HTTP client
  components/    DiscoveryCard (raw card), Feed, DiscoveryDetail (summary on open), ChatPane
  pages/         HomePage (Today in AI / Hub radar tabs)
  types/         FeedItem, Discovery, chat DTOs
  test/          Vitest setup
```
