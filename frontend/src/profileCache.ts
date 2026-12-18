import { api, localSignupEnabled, type ProfileType, type Session } from './api'

export type VolunteerProfile = { name: string; phone: string; description: string }
export type ShelterProfile = { shelterName: string; location: string; phone: string; description: string }
export type AccountProfile = VolunteerProfile | ShelterProfile

const cacheKey = localSignupEnabled ? 'myapp.local-dev.profile-cache' : 'myapp.account-profile'

type CachedAccount = { email: string; role: ProfileType; profile: AccountProfile | null }

export function accountSession(value: unknown): Session {
  if (value && typeof value === 'object' && 'email' in value && typeof value.email === 'string'
    && 'role' in value && (value.role === 'volunteer' || value.role === 'shelter-coordinator')) {
    return { email: value.email, role: value.role }
  }
  throw new Error('The server returned an invalid account session.')
}

function profileFrom(value: unknown, role: ProfileType): AccountProfile | null {
  if (!value || typeof value !== 'object' || !('phone' in value) || typeof value.phone !== 'string'
    || !('description' in value) || typeof value.description !== 'string') return null
  const fields = { phone: value.phone, description: value.description }
  if (role === 'volunteer' && 'name' in value && typeof value.name === 'string') {
    return { name: value.name, ...fields }
  }
  if (role === 'shelter-coordinator' && 'shelterName' in value && typeof value.shelterName === 'string'
    && 'location' in value && typeof value.location === 'string') {
    return { shelterName: value.shelterName, location: value.location, ...fields }
  }
  return null
}

function readAccountCache(): unknown {
  try {
    const stored = sessionStorage.getItem(cacheKey)
    return stored ? JSON.parse(stored) : null
  } catch {
    return null
  }
}

function belongsToSession(value: unknown, session: Session): value is { profile: unknown } {
  return Boolean(value && typeof value === 'object'
    && 'email' in value && value.email === session.email
    && 'role' in value && value.role === session.role
    && 'profile' in value)
}

function writeAccountCache(value: CachedAccount) {
  try {
    sessionStorage.setItem(cacheKey, JSON.stringify(value))
  } catch {
    // Profile display stays available in memory when browser storage is unavailable.
  }
}

export function cacheVerifiedSession(session: Session): AccountProfile | null {
  const stored = readAccountCache()
  const profile = belongsToSession(stored, session) ? profileFrom(stored.profile, session.role) : null
  writeAccountCache({ email: session.email, role: session.role, profile })
  return profile
}

export function cacheVerifiedProfile(session: Session, details: AccountProfile) {
  // A response from a previous account must not recreate a cache after logout or an account switch.
  if (belongsToSession(readAccountCache(), session)) {
    const profile = profileFrom(details, session.role)
    if (profile) writeAccountCache({ email: session.email, role: session.role, profile })
  }
}

export function clearAccountCache() {
  try {
    sessionStorage.removeItem(cacheKey)
  } catch {
    // Storage can be disabled by the browser.
  }
}

export async function requestAccountProfile(session: Session, options?: RequestInit): Promise<AccountProfile> {
  const path = session.role === 'shelter-coordinator' ? '/shelter_profile' : '/profile'
  const data = await api<unknown>(path, options)
  const profile = profileFrom(data, session.role)
  if (!profile) throw new Error('The server returned invalid profile details.')
  return profile
}
