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

Use **Run stub pipeline** on the home page to seed discoveries (requires backend + Mongo).

## Test

```bash
npm test
npm run build
```

## Layout

```text
src/
  api/           HTTP client
  components/    DiscoveryCard, Feed, DiscoveryDetail
  pages/         HomePage
  types/         Discovery DTOs
  test/          Vitest setup
```
