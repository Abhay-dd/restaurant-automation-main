import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { setUnauthenticatedHandler } from '../api/client'
import { authApi, staffApi } from '../api/services'

const AuthContext = createContext(null)

// Pages that never need the current session on load: the login page gets it from the sign-in response itself,
// and guest pages (table QR menu, public bill) have no staff session at all. Skipping /auth/me there avoids a
// pointless request and a 401 in the logs on every visit.
const NO_SESSION_CHECK = /^\/(login\/?$|r\/|b\/)/
const needsSessionCheck = (path) => !NO_SESSION_CHECK.test(path)

export function AuthProvider({ children }) {
  const [session, setSession] = useState(null) // { user, role, restaurant, group }
  const [loading, setLoading] = useState(true)
  const [notice, setNotice] = useState('')

  useEffect(() => {
    setUnauthenticatedHandler((code) => {
      setSession(null)
      setNotice(code === 'RESTAURANT_SUSPENDED' ? "This restaurant's access is suspended." : '')
    })
    // Restoring a session (page refresh, opening a bookmarked staff page) still asks the server: the cookie is
    // httpOnly, so only the server can tell whether it is valid.
    if (!needsSessionCheck(window.location.pathname)) {
      setLoading(false)
      return
    }
    authApi
      .me()
      .then(setSession)
      .catch(() => setSession(null))
      .finally(() => setLoading(false))
  }, [])

  const login = async (body) => {
    const s = await authApi.login(body)
    setNotice('')
    setSession(s)
    return s
  }

  const logout = async () => {
    await authApi.logout().catch(() => {})
    setSession(null)
  }

  // Continue at another outlet of the same chain (no new sign-in). Reload so every screen loads that outlet's data.
  const switchOutlet = async (restaurantId) => {
    await authApi.switchOutlet(restaurantId)
    window.location.reload()
  }

  // Blueprint §2: staff start/end their own shift
  const setOnDuty = async (onDuty) => {
    const me = await staffApi.setOwnDuty(onDuty)
    setSession((s) => ({ ...s, on_duty: me.on_duty }))
  }

  // After editing your own profile: keep shift state, take the rest from the server's answer.
  const refreshSession = (s) => setSession((cur) => ({ ...s, on_duty: cur?.on_duty ?? s.on_duty }))

  const hasRole = useCallback((...roles) => !!session && roles.includes(session.role), [session])

  return (
    <AuthContext.Provider value={{ session, user: session?.user, loading, notice, login, logout, hasRole, setOnDuty, refreshSession, switchOutlet }}>
      {children}
    </AuthContext.Provider>
  )
}

export const useAuth = () => useContext(AuthContext)
