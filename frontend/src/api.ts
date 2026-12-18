import { useEffect, useState } from 'react'

declare const __MYAPP_BACKEND_ENABLED__: boolean

export const backendEnabled = __MYAPP_BACKEND_ENABLED__
export const localSignupEnabled = import.meta.env.DEV && !backendEnabled
  && typeof window !== 'undefined' && ['localhost', '127.0.0.1', '[::1]'].includes(window.location.hostname)
export const accountFlowAvailable = backendEnabled || localSignupEnabled
export const sessionExpiredEvent = 'myapp:session-expired'

export const profileTypes = {
  'shelter-coordinator': 'Shelter Coordinator',
  volunteer: 'Volunteer',
} as const

export type ProfileType = keyof typeof profileTypes
export type Session = { email: string; role: ProfileType }

export class ApiError extends Error {
  constructor(public readonly status: number, message: string) {
    super(message)
  }
}

export async function api<T>(path: string, options: RequestInit = {}): Promise<T> {
  // Local development bypasses the network. The production backend contract stays intact.
  if (import.meta.env.DEV && localSignupEnabled) {
    const { localRequest } = await import('./localDevData')
    options.signal?.throwIfAborted()
    return localRequest(path, options) as T
  }
  if (!backendEnabled) throw new ApiError(503, 'The backend is not connected.')
  if (!window.isSecureContext) throw new ApiError(0, 'Use HTTPS to connect to the backend outside localhost.')
  let response: Response
  try {
    response = await fetch('/backend' + path, {
      ...options,
      headers: options.body ? { 'Content-Type': 'application/json' } : undefined,
      credentials: 'same-origin',
      cache: 'no-store',
      redirect: 'error',
    })
  } catch (error) {
    if (options.signal?.aborted) throw error
    throw new Error('Could not connect to the myapp server.')
  }
  if (response.status === 401 && !['/signin', '/session'].includes(path)) {
    window.dispatchEvent(new Event(sessionExpiredEvent))
  }
  const data = await response.json().catch(() => null)
  if (!response.ok) throw new ApiError(response.status, data?.error ?? 'The server could not complete the request.')
  if (data === null) throw new Error('The myapp server returned an unexpected response.')
  return data
}

export const dashboardRefreshMs = 30_000

export function useServerData<T>(path: string | null, refreshIntervalMs?: number) {
  const [data, setData] = useState<T | null>(null)
  const [error, setError] = useState('')
  const [revision, setRevision] = useState(0)

  useEffect(() => {
    if (path === null) return
    const endpoint = path
    const controller = new AbortController()
    let timer: number | undefined

    async function load() {
      try {
        const result = await api<T>(endpoint, { signal: controller.signal })
        if (!controller.signal.aborted) {
          setData(result)
          setError('')
        }
      } catch (failure) {
        if (!controller.signal.aborted) setError(failure instanceof Error ? failure.message : 'The data could not be loaded.')
      } finally {
        if (!controller.signal.aborted && refreshIntervalMs) {
          timer = window.setTimeout(load, refreshIntervalMs)
        }
      }
    }

    void load()
    return () => {
      controller.abort()
      window.clearTimeout(timer)
    }
  }, [path, refreshIntervalMs, revision])

  return { data, setData, error, refresh: () => setRevision((value) => value + 1) }
}
