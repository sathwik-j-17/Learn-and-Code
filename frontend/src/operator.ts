const KEY = 'radar.operator'

/** Refresh sources / Reload feed are for whoever runs the site, not for visitors. Open the site
 * once with ?operator=1 to show them in this browser; ?operator=0 hides them again. */
export function isOperator(): boolean {
  try {
    const flag = new URLSearchParams(window.location.search).get('operator')
    if (flag === '1') window.localStorage.setItem(KEY, '1')
    if (flag === '0') window.localStorage.removeItem(KEY)
    return window.localStorage.getItem(KEY) === '1'
  } catch {
    return false
  }
}
