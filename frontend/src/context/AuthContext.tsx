import React, { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { api, clearStoredTokens, getStoredToken, setStoredTokens, silentCookieRefresh } from '../lib/api'
import { queryClient } from '../lib/queryClient'
import type { AuthResponse, UserSummary } from '../types'

interface AuthContextValue {
  user: UserSummary | null
  loading: boolean
  isAuthenticated: boolean
  isCustomer: boolean
  isAdminOrStaff: boolean
  isOwner: boolean
  hasActiveMembership: boolean
  hasPermission: (key: string) => boolean
  login: (identifier: string, password: string, portal?: 'customer' | 'admin') => Promise<AuthResponse>
  completeAuth: (auth: AuthResponse) => UserSummary | null
  register: (payload: { full_name: string; email: string; phone: string; password: string }) => Promise<UserSummary>
  logout: () => Promise<void>
  logoutAll: () => Promise<void>
  refreshUser: () => Promise<void>
}

const AuthContext = createContext<AuthContextValue | null>(null)

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<UserSummary | null>(null)
  const [loading, setLoading] = useState(true)

  const refreshUser = useCallback(async () => {
    let token = getStoredToken()
    if (!token) {
      // Restore session silently from HttpOnly refresh cookie after page reload
      token = await silentCookieRefresh()
    }
    if (!token) {
      setUser(null)
      setLoading(false)
      return
    }
    try {
      const { data } = await api.get<UserSummary>('/auth/me')
      setUser(data)
    } catch {
      clearStoredTokens()
      setUser(null)
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    refreshUser()
  }, [refreshUser])

  const completeAuth = useCallback((auth: AuthResponse): UserSummary | null => {
    if (auth.access_token && auth.user) {
      setStoredTokens(auth.access_token)
      setUser(auth.user)
      queryClient.clear()
      return auth.user
    }
    return null
  }, [])

  const login = useCallback(
    async (identifier: string, password: string, portal?: 'customer' | 'admin'): Promise<AuthResponse> => {
      const { data } = await api.post<AuthResponse>('/auth/login', { identifier, password, portal })
      if (data.access_token && data.user && !data.requires_2fa) {
        completeAuth(data)
      }
      return data
    },
    [completeAuth]
  )

  const register = useCallback(
    async (payload: { full_name: string; email: string; phone: string; password: string }) => {
      const { data } = await api.post<AuthResponse>('/auth/register', payload)
      if (!data.access_token || !data.user) {
        throw new Error('Registration did not return a valid session.')
      }
      completeAuth(data)
      return data.user
    },
    [completeAuth]
  )

  const logout = useCallback(async () => {
    try {
      await api.post('/auth/logout', {})
    } catch {
      // Ignore network errors during logout
    }
    clearStoredTokens()
    setUser(null)
    queryClient.clear()
  }, [])

  const logoutAll = useCallback(async () => {
    try {
      await api.post('/auth/logout-all', {})
    } catch {
      // Ignore network errors
    }
    clearStoredTokens()
    setUser(null)
    queryClient.clear()
  }, [])

  return (
    <AuthContext.Provider
      value={{
        user,
        loading,
        isAuthenticated: !!user,
        isCustomer: user?.role === 'CUSTOMER',
        isAdminOrStaff: user?.role === 'OWNER' || user?.role === 'STAFF',
        isOwner: user?.role === 'OWNER',
        hasActiveMembership: !!user?.has_active_membership,
        hasPermission: (key: string) =>
          user?.role === 'OWNER' || (user?.permissions || []).includes(key),
        login,
        completeAuth,
        register,
        logout,
        logoutAll,
        refreshUser,
      }}
    >
      {children}
    </AuthContext.Provider>
  )
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext)
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider')
  return ctx
}
