# Frontend — AI Knowledge Radar

React + Vite + TypeScript discovery feed UI.

## Setup

```bash
cd frontend
npm install
# Leave VITE_API_URL unset: Vite proxies /api to :8000 so auth cookies work same-origin.
```

## Run

Start the backend first, then:

```bash
npm run dev
```

Open http://localhost:5173

The home page has one box for searching and asking, type chips (All, Papers, Models, Repos, News) and an **Ask AI** panel on the right (a bottom sheet on phones). Opening a card generates its summary and offers a **Summary | Ask AI** tab bar; Ask AI is about that post, or all posts.

The app opens on **Log in** (`/login`) until a session is restored. **Register** is at `/register`. Auth uses HttpOnly JWT access and refresh cookies; the feed, search, summarize and chat need that session.

Visitors do not see the operator buttons. Open the site once with `?operator=1` to show **Refresh sources** and **Reload feed** in that browser (`?operator=0` hides them again). Refreshing needs the backend, Mongo and, when set, the pipeline token.

## Test

```bash
npm test
npm run lint
npm run build   # tsc typecheck + Vite build
```

## Layout

```text
src/
  api/           HTTP client (credentials: include)
  auth/          AuthContext, login/refresh API helpers
  pages/         HomePage, ChatsPage, LoginPage, RegisterPage
  components/    DiscoveryCard (raw card), Feed, FilterChips, Omnibox, ResultsBar, AskPanel,
                 AskLauncher, DiscoveryDetail (summary on open), ChatPane, ThreadList
  chat/          starter questions and relative time helpers
  hooks/         useSearch
  pages/         HomePage (header, type chips, feed, right-hand Ask AI / post panel); /chats for history
  types/         FeedItem, Discovery, chat DTOs
  test/          Vitest setup
```
