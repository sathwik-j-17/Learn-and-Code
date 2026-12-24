const SEEN_KEY = 'radar.askSeen'

export function askSeen(): boolean {
  try {
    return window.localStorage.getItem(SEEN_KEY) === '1'
  } catch {
    return true // storage blocked: skip the first-visit hint rather than show it every time
  }
}

export function markAskSeen(): void {
  try {
    window.localStorage.setItem(SEEN_KEY, '1')
  } catch {
    // ignore
  }
}
