import { useCallback, useEffect, useMemo, useRef, useState, type Dispatch, type SetStateAction } from 'react'
import { clearFeedback, removeBookmark, saveBookmark, setFeedback } from '../api/client'
import type { ItemActionHandlers } from '../components/ItemActions'
import type { FeedItem } from '../types/discovery'

interface Options {
  items: FeedItem[]
  setItems: Dispatch<SetStateAction<FeedItem[]>>
  /** Changes whenever a different list is loaded. */
  view: { current: number }
  /** The list on screen is Saved, so unsaving removes the card. */
  onSavedView: boolean
  selectedId: string | null
  setSelectedId: Dispatch<SetStateAction<string | null>>
}

const ERROR_MS = 6000

/** Optimistic save and vote toggles for the list on screen, reverted when the server refuses. */
export function useItemActions({ items, setItems, view, onSavedView, selectedId, setSelectedId }: Options) {
  const inFlight = useRef(new Map<string, Promise<void>>())
  const optimistic = useRef(new Map<string, { id: string; change: Partial<FeedItem> }>())
  const [pending, setPending] = useState<ReadonlySet<string>>(new Set())
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!error) return
    const timer = setTimeout(() => setError(null), ERROR_MS)
    return () => clearTimeout(timer)
  }, [error])

  const patch = useCallback(
    (id: string, change: Partial<FeedItem>) =>
      setItems((current) => current.map((i) => (i.id === id ? { ...i, ...change } : i))),
    [setItems],
  )

  const run = useCallback(
    (
      key: string,
      change: { id: string; change: Partial<FeedItem> },
      request: () => Promise<unknown>,
      undo: () => void,
      failure: string,
    ) => {
      setError(null)
      optimistic.current.set(key, change)
      const task = Promise.resolve()
        .then(request)
        .then(() => undefined)
        .catch(() => {
          undo()
          setError(failure)
        })
        .finally(() => {
          optimistic.current.delete(key)
          inFlight.current.delete(key)
          setPending(new Set(inFlight.current.keys()))
        })
      inFlight.current.set(key, task)
      setPending(new Set(inFlight.current.keys()))
    },
    [],
  )

  const onBookmark = useCallback(
    (item: FeedItem) => {
      const key = `bookmark:${item.id}`
      if (inFlight.current.has(key)) return
      const wasSaved = item.bookmarked ?? false

      if (wasSaved && onSavedView) {
        const index = items.findIndex((i) => i.id === item.id)
        const startedIn = view.current
        const wasOpen = selectedId === item.id
        setItems((current) => current.filter((i) => i.id !== item.id))
        if (wasOpen) setSelectedId(null)
        run(
          key,
          { id: item.id, change: { bookmarked: false } },
          () => removeBookmark(item.id),
          () => {
            if (view.current !== startedIn) {
              patch(item.id, { bookmarked: true })
              return
            }
            setItems((current) => {
              if (current.some((i) => i.id === item.id)) return current
              const next = [...current]
              next.splice(Math.max(0, Math.min(index, next.length)), 0, item)
              return next
            })
            if (wasOpen) setSelectedId((current) => current ?? item.id)
          },
          'Could not remove that from Saved. Try again.',
        )
        return
      }

      patch(item.id, { bookmarked: !wasSaved })
      run(
        key,
        { id: item.id, change: { bookmarked: !wasSaved } },
        () => (wasSaved ? removeBookmark(item.id) : saveBookmark(item.id)),
        () => patch(item.id, { bookmarked: wasSaved }),
        wasSaved ? 'Could not remove that from Saved. Try again.' : 'Could not save that post. Try again.',
      )
    },
    [items, onSavedView, patch, run, selectedId, setItems, setSelectedId, view],
  )

  // Only the icon changes here; the new order shows up on the next feed load.
  const onFeedback = useCallback(
    (item: FeedItem, value: 1 | -1) => {
      const key = `feedback:${item.id}`
      if (inFlight.current.has(key)) return
      const before = item.feedback ?? 0
      const next = before === value ? 0 : value
      patch(item.id, { feedback: next })
      run(
        key,
        { id: item.id, change: { feedback: next } },
        () => (next === 0 ? clearFeedback(item.id) : setFeedback(item.id, next)),
        () => patch(item.id, { feedback: before }),
        'Could not save your feedback. Try again.',
      )
    },
    [patch, run],
  )

  /** Wait for running toggles so the next list load reflects them. */
  const settle = useCallback(async () => {
    if (inFlight.current.size) await Promise.all(inFlight.current.values())
  }, [])

  /** Keep running toggles visible on a list that was fetched before they finished. */
  const withPending = useCallback((list: FeedItem[]) => {
    if (!optimistic.current.size) return list
    const changes = [...optimistic.current.values()]
    return list.map((item) =>
      changes.reduce((acc, c) => (c.id === item.id ? { ...acc, ...c.change } : acc), item),
    )
  }, [])

  const actions: ItemActionHandlers = useMemo(
    () => ({ onBookmark, onFeedback, isPending: (key: string) => pending.has(key) }),
    [onBookmark, onFeedback, pending],
  )

  return { actions, error, dismissError: () => setError(null), settle, withPending }
}
