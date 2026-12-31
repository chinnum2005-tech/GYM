import axios, { AxiosError, InternalAxiosRequestConfig } from 'axios'

const API_BASE = import.meta.env.VITE_API_BASE_URL || '/api/v1'

// Legacy localStorage keys purged automatically so long-lived tokens are never left in JS-readable storage.
const LEGACY_TOKEN_KEY = 'aig_access_token'
const LEGACY_REFRESH_KEY = 'aig_refresh_token'

// Short-lived access token lives strictly in JS memory (never localStorage/sessionStorage).
// Long-lived refresh token lives strictly in an HttpOnly cookie set by the backend.
let memoryAccessToken: string | null = null

try {
  localStorage.removeItem(LEGACY_TOKEN_KEY)
  localStorage.removeItem(LEGACY_REFRESH_KEY)
} catch {
  // Ignore storage restrictions
}

export const api = axios.create({
  baseURL: API_BASE,
  withCredentials: true,
  headers: {
    'Content-Type': 'application/json',
    'X-Requested-With': 'XMLHttpRequest',
  },
})

export function getStoredToken(): string | null {
  return memoryAccessToken
}

export function setStoredTokens(access: string) {
  memoryAccessToken = access
}

export function clearStoredTokens() {
  memoryAccessToken = null
  try {
    localStorage.removeItem(LEGACY_TOKEN_KEY)
    localStorage.removeItem(LEGACY_REFRESH_KEY)
  } catch {
    // Ignore storage restrictions
  }
}

export async function silentCookieRefresh(): Promise<string | null> {
  try {
    const resp = await axios.post(
      `${API_BASE}/auth/refresh`,
      {},
      { withCredentials: true, headers: { 'X-Requested-With': 'XMLHttpRequest' } }
    )
    const accessToken = resp.data?.access_token as string | undefined
    if (accessToken) {
      setStoredTokens(accessToken)
      return accessToken
    }
    return null
  } catch {
    clearStoredTokens()
    return null
  }
}

api.interceptors.request.use((config: InternalAxiosRequestConfig) => {
  const token = getStoredToken()
  if (token && config.headers) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

let isRefreshing = false
let refreshQueue: Array<(token: string | null) => void> = []

api.interceptors.response.use(
  (response) => response,
  async (error: AxiosError) => {
    const original = error.config as InternalAxiosRequestConfig & { _retry?: boolean }
    const url = original?.url || ''
    const isAuthEndpoint =
      url.includes('/auth/login') ||
      url.includes('/auth/register') ||
      url.includes('/auth/refresh') ||
      url.includes('/auth/2fa/')

    if (error.response?.status === 401 && !original?._retry && !isAuthEndpoint) {
      if (isRefreshing) {
        return new Promise((resolve, reject) => {
          refreshQueue.push((newToken) => {
            if (!newToken) return reject(error)
            original.headers.Authorization = `Bearer ${newToken}`
            resolve(api(original))
          })
        })
      }

      original._retry = true
      isRefreshing = true
      try {
        const resp = await axios.post(
      `${API_BASE}/auth/refresh`,
      {},
      { withCredentials: true, headers: { 'X-Requested-With': 'XMLHttpRequest' } }
    )
        const { access_token } = resp.data
        if (!access_token) throw new Error('Refresh failed')
        setStoredTokens(access_token)
        refreshQueue.forEach((cb) => cb(access_token))
        refreshQueue = []
        original.headers.Authorization = `Bearer ${access_token}`
        return api(original)
      } catch (refreshErr) {
        clearStoredTokens()
        refreshQueue.forEach((cb) => cb(null))
        refreshQueue = []
        return Promise.reject(refreshErr)
      } finally {
        isRefreshing = false
      }
    }

    return Promise.reject(error)
  }
)

export function extractErrorMessage(err: unknown, fallback = 'Something went wrong. Please try again.'): string {
  if (axios.isAxiosError(err)) {
    const data = err.response?.data as { detail?: string | Array<{ msg: string }> } | undefined
    if (typeof data?.detail === 'string') return data.detail
    if (Array.isArray(data?.detail) && data.detail.length > 0) {
      return data.detail.map((d) => d.msg).join(', ')
    }
    return err.message || fallback
  }
  if (err instanceof Error) return err.message
  return fallback
}

export async function downloadAuthenticatedFile(url: string, filename: string) {
  const resp = await api.get(url, { responseType: 'blob' })
  const blobUrl = window.URL.createObjectURL(new Blob([resp.data]))
  const a = document.createElement('a')
  a.href = blobUrl
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  window.URL.revokeObjectURL(blobUrl)
}
