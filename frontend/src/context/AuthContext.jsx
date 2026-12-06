import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { setUnauthenticatedHandler } from '../api/client'
import { authApi, staffApi } from '../api/services'

const AuthContext = createContext(null)

export function AuthProvider({ children }) {
  const [session, setSession] = useState(null) // { user, role, restaurant, group }
  const [loading, setLoading] = useState(true)
  const [notice, setNotice] = useState('')

  useEffect(() => {
    setUnauthenticatedHandler((code) => {
      setSession(null)
      setNotice(code === 'RESTAURANT_SUSPENDED' ? "This restaurant's access is suspended." : '')
    })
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

  // Blueprint §2: staff start/end their own shift
  const setOnDuty = async (onDuty) => {
    const me = await staffApi.setOwnDuty(onDuty)
    setSession((s) => ({ ...s, on_duty: me.on_duty }))
  }

  const hasRole = useCallback((...roles) => !!session && roles.includes(session.role), [session])

  return (
    <AuthContext.Provider value={{ session, user: session?.user, loading, notice, login, logout, hasRole, setOnDuty }}>
      {children}
    </AuthContext.Provider>
  )
}

export const useAuth = () => useContext(AuthContext)
