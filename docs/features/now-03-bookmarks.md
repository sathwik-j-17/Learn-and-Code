# Slice 3 — Bookmarks / read-later

**Status:** `done`  
**Depends on:** [Slice 1 — mandatory login](./now-01-mandatory-login.md)  
**Next:** [Slice 4 — thumbs](./now-04-thumbs.md)  
**Plan index:** [now-implementation-plan.md](./now-implementation-plan.md)

## 1. Problem & goals

A signed-in user can read the feed, but cannot keep an item. Closing the page loses the place they cared about, and another device cannot see it.

This slice adds a personal read-later list:

- Save an item to the account
- See saved items on any device after login
- Remove a save

Bookmarks do not change ranking in this slice. Thumbs (slice 4) are separate.

## 2. User stories

- As a signed-in user, I bookmark a card and find it later under Saved.
- As a signed-in user, I open Saved on another device and see the same items.
- As a signed-in user, I un-bookmark an item and it leaves Saved.
- As a signed-in user, bookmarking the same item twice does not create a duplicate.

## 3. Functional requirements

- Bookmark key is the raw item id (`FeedItem.id`), the same id used by summarize and chat.
- Save is idempotent: posting an already saved item returns the existing bookmark.
- Saved list returns feed-card fields so the UI can reuse `Feed` / cards.
- Saved list is newest bookmark first.
- If the raw item was deleted from the library, omit it from the list (or show a tombstone — prefer omit).
- Opening a saved item uses the existing detail / summarize / chat flow.
- Bookmarks are private. There is no public saved list.

## 4. Non-functional

- All bookmark routes require `CurrentUser`
- Mutating routes use the Origin check
- Unique index prevents duplicates under concurrent clicks
- Listing bookmarks must not call the LLM

## 5. Data model

```text
bookmarks
  id
  user_id
  item_id          # raw item id
  created_at
```

Indexes:

- unique `(user_id, item_id)`
- `(user_id, created_at desc)`

No change to `raw_items` or `discoveries`. Summaries stay a shared cache.

## 6. API

| Method | Path | Purpose |
|---|---|---|
| GET | `/api/v1/me/bookmarks` | `{ items: FeedItemOut[], count }` newest first, at most 100 |
| POST | `/api/v1/me/bookmarks` | Body `{ "item_id": "..." }` → `{ id, item_id, created_at, item }`. Unknown item → 404 |
| DELETE | `/api/v1/me/bookmarks/{item_id}` | Remove. Always `{ "ok": true }`, even if already gone, so the UI can un-toggle safely |
| GET | `/api/v1/feed` | Includes `bookmarked: true/false` on each card |

Feed, local search, web search, and item detail all carry `bookmarked` for the current user, so the card icon stays honest after reload.

## 7. UI / UX

- Bookmark icon on each card and on the detail pane
- Filled icon when saved
- New filter chip **Saved** next to All / Papers / Models / Repos / News
- Saved empty state: “No saved items yet.”
- Toggle is optimistic; revert on API error
- One request per item at a time
- Picking Saved during a search leaves the search
- Unsaving on Saved removes the card at once and restores it if the request fails

## 8. Implementation notes

| Concern | Location |
|---|---|
| Use cases | `backend/app/application/bookmarks.py` |
| Port + Mongo / memory repos | `BookmarkRepository` in `domain/ports.py`, `adapters/persistence/personal.py` |
| HTTP | `backend/app/api/v1/me.py` (bookmarks now; thumbs can join this router in slice 4) |
| Feed enrichment | `application/item_state.py` loads this user’s bookmark ids after ranking and sets `bookmarked` |
| Frontend | `ItemActions`, `useItemActions`, `DiscoveryCard`, `DiscoveryDetail`, `FilterChips` / `HomePage`, `api/client.ts` |

Keep ownership checks in the application layer: every query includes `user_id` from `CurrentUser`.

## 9. Test plan

- User A bookmarks item X; user B’s list does not contain X
- Double POST does not duplicate
- DELETE removes it from GET
- Unknown `item_id` → 404
- Unauthenticated → 401
- Feed card `bookmarked` flips after save
- Frontend: Saved chip lists mocked bookmarks; toggle calls the API

## 10. Exit criteria

- [x] Signed-in user can save, list, and remove bookmarks
- [x] Saves sync across sessions for the same account
- [x] Users cannot see each other’s bookmarks
- [x] Saved chip and card icon work
- [x] No LLM call on bookmark read/write

## 11. Out of scope

- Folders, tags, notes on a bookmark
- Ranking boost from bookmarks (slice 6 companion idea stays later)
- Sharing a saved list
- Read / unread state (not selected)

## 12. Open questions

None.
