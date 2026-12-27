import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from 'react'
import { setSignedOutHandler } from '../api/client'
import { fetchMeOrNull, login as apiLogin, logout as apiLogout, register as apiRegister } from './api'
import type { AuthUser } from './types'

interface AuthContextValue {
  user: AuthUser | null
  loading: boolean
  bootError: string | null
  login: (email: string, password: string) => Promise<void>
  register: (email: string, password: string, displayName: string) => Promise<void>
  logout: () => Promise<void>
  retryBoot: () => Promise<void>
}

const AuthContext = createContext<AuthContextValue | null>(null)

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AuthUser | null>(null)
  const [loading, setLoading] = useState(true)
  const [bootError, setBootError] = useState<string | null>(null)

  const applySession = useCallback(async () => {
    try {
      const me = await fetchMeOrNull()
      setUser(me)
      setBootError(null)
    } catch (err) {
      setUser(null)
      setBootError(err instanceof Error ? err.message : 'Could not check the current session')
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    setSignedOutHandler(() => setUser(null))
    return () => setSignedOutHandler(null)
  }, [])

  useEffect(() => {
    let cancelled = false
    void (async () => {
      try {
        const me = await fetchMeOrNull()
        if (!cancelled) {
          setUser(me)
          setBootError(null)
        }
      } catch (err) {
        if (!cancelled) {
          setUser(null)
          setBootError(err instanceof Error ? err.message : 'Could not check the current session')
        }
      } finally {
        if (!cancelled) setLoading(false)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [])

  const retryBoot = useCallback(async () => {
    setLoading(true)
    await applySession()
  }, [applySession])

  const login = useCallback(async (email: string, password: string) => {
    const next = await apiLogin(email, password)
    setUser(next)
    setBootError(null)
  }, [])

  const register = useCallback(async (email: string, password: string, displayName: string) => {
    const next = await apiRegister(email, password, displayName)
    setUser(next)
    setBootError(null)
  }, [])

  const logout = useCallback(async () => {
    try {
      await apiLogout()
    } finally {
      setUser(null)
    }
  }, [])

  const value = useMemo(
    () => ({ user, loading, bootError, login, register, logout, retryBoot }),
    [user, loading, bootError, login, register, logout, retryBoot],
  )

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used within AuthProvider')
  return ctx
}
