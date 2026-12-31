import React, { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { api, clearStoredTokens, getStoredToken, setStoredTokens } from '../lib/api'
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
  login: (identifier: string, password: string, portal?: 'customer' | 'admin') => Promise<UserSummary>
  register: (payload: { full_name: string; email: string; phone: string; password: string }) => Promise<UserSummary>
  logout: () => Promise<void>
  refreshUser: () => Promise<void>
}

const AuthContext = createContext<AuthContextValue | null>(null)

export const AuthProvider: React.FC<{ children: React.ReactNode }> = ({ children }) => {
  const [user, setUser] = useState<UserSummary | null>(null)
  const [loading, setLoading] = useState(true)

  const refreshUser = useCallback(async () => {
    const token = getStoredToken()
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

  const login = useCallback(
    async (identifier: string, password: string, portal?: 'customer' | 'admin') => {
      const { data } = await api.post<AuthResponse>('/auth/login', { identifier, password, portal })
      setStoredTokens(data.access_token, data.refresh_token)
      setUser(data.user)
      queryClient.clear()
      return data.user
    },
    []
  )

  const register = useCallback(
    async (payload: { full_name: string; email: string; phone: string; password: string }) => {
      const { data } = await api.post<AuthResponse>('/auth/register', payload)
      setStoredTokens(data.access_token, data.refresh_token)
      setUser(data.user)
      queryClient.clear()
      return data.user
    },
    []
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
        register,
        logout,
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
