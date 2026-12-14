import { useState } from 'react'
import { askSeen } from './askSeen'

/** Labelled floating button that opens the Ask AI panel. The first visit also gets a one-line
 * hint, until the panel has been opened once. */
export function AskLauncher({ onOpen }: { onOpen: () => void }) {
  const [showHint] = useState(() => !askSeen())
  return (
    <div className="launcher">
      {showHint ? <p className="launcher__hint">Ask anything about AI, or about these posts.</p> : null}
      <button type="button" className="launcher__button" onClick={onOpen}>
        Ask AI
      </button>
    </div>
  )
}
