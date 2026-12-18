import { ApiError, type Session } from './api'

const sessionKey = 'myapp.local-dev.account'
const requestKey = 'myapp.local-dev.requests'
const completedKey = 'myapp.local-dev.completed-deliveries'
const shelter = { name: 'Local Test Shelter', location: '100 Queen St W, Toronto, ON' }
const orderedDeliveries = [
  {
    id: 'DEV-001',
    distance: 7,
    source: 'Toronto Reference Library',
    pickupAddress: '789 Yonge St, Toronto, ON',
    shelter,
  },
  {
    id: 'DEV-002',
    distance: 5.8,
    source: 'Community Supply Hub',
    pickupAddress: '175 Bloor St E, Toronto, ON',
    shelter,
  },
]

const intermediatePoints: Record<string, { position: string; label: string }[]> = {
  'DEV-001': [
    { position: '43.66667, -79.40385', label: 'Bloor St W & Spadina Ave' },
    { position: '43.64269, -79.39404', label: 'Front St W & Spadina Ave' },
  ],
  'DEV-002': [
    { position: '43.66667, -79.40385', label: 'Bloor St W & Spadina Ave' },
  ],
}

function deliveryQueue(completedIds: string[]) {
  const remaining = orderedDeliveries.filter(({ id }) => !completedIds.includes(id))
  return {
    current: remaining[0] ?? null,
    upcoming: remaining.slice(1),
    completed: orderedDeliveries.filter(({ id }) => completedIds.includes(id)),
  }
}

type Item = { supply: string; quantity: number }
type SupplyRequest = { id: number; items: Item[] }

const initialRequests: SupplyRequest[] = [
  { id: 1, items: [{ supply: 'Blankets', quantity: 12 }, { supply: 'Winter jackets', quantity: 8 }] },
]

function exampleAccount(email: unknown): Session | null {
  if (typeof email !== 'string') return null
  const address = email.trim().toLowerCase().replace(/^(volunteer|shelter)\.gmail\.com$/, '$1@gmail.com')
  if (address === 'volunteer@gmail.com') return { email: address, role: 'volunteer' }
  if (address === 'shelter@gmail.com') return { email: address, role: 'shelter-coordinator' }
  return null
}

function stored<T>(key: string, fallback: T): T {
  const value = sessionStorage.getItem(key)
  return value === null ? fallback : JSON.parse(value) as T
}

function store(key: string, value: unknown) {
  sessionStorage.setItem(key, JSON.stringify(value))
}

// This adapter handles only local development data and is excluded from production builds.
export function localRequest(path: string, options: RequestInit): unknown {
  const method = options.method ?? 'GET'
  const { pathname, searchParams } = new URL(path, 'http://localhost')
  const body = typeof options.body === 'string' ? JSON.parse(options.body) : {}

  if (pathname === '/signin' && method === 'POST') {
    const account = exampleAccount(body.email)
    if (!account) throw new ApiError(400, 'Use volunteer@gmail.com or shelter@gmail.com for local testing.')
    store(sessionKey, account.email)
    return account
  }

  if (pathname === '/logout' && method === 'POST') {
    sessionStorage.removeItem(sessionKey)
    return { ok: true }
  }

  const account = exampleAccount(stored(sessionKey, ''))
  if (!account) throw new ApiError(401, 'Open a local test account first.')
  if (pathname === '/session') return account

  const volunteer = account.role === 'volunteer'
  const profileKey = 'myapp.local-dev.details.' + account.email
  const defaultDetails = volunteer
    ? { name: 'Test Volunteer', phone: '', description: 'Local volunteer account' }
    : { shelterName: shelter.name, location: shelter.location, phone: '', description: 'Local shelter account' }

  if (pathname === (volunteer ? '/profile' : '/shelter_profile')) {
    if (method === 'PUT') {
      store(profileKey, body)
      return body
    }
    return stored(profileKey, defaultDetails)
  }

  if (volunteer) {
    const completion = stored<string[] | boolean>(completedKey, [])
    // Preserve the completed delivery from the earlier single-request flow.
    const completedIds = Array.isArray(completion) ? completion : completion ? ['DEV-001'] : []
    const queue = deliveryQueue(completedIds)

    if (pathname === '/volunteer_requests' && method === 'GET') return queue
    if (pathname === '/complete_delivery' && method === 'POST') {
      if (!orderedDeliveries.some(({ id }) => id === body.id)) throw new ApiError(404, 'Delivery not found.')
      if (completedIds.includes(body.id)) return queue
      if (queue.current?.id !== body.id) throw new ApiError(409, 'Only the current delivery can be completed.')
      const updatedIds = [...completedIds, body.id]
      store(completedKey, updatedIds)
      return deliveryQueue(updatedIds)
    }

    const delivery = orderedDeliveries.find(({ id }) => id === searchParams.get('id'))
    if (delivery && method === 'GET') {
      if (pathname === '/volunteer_request') {
        const status = completedIds.includes(delivery.id) ? 'completed'
          : queue.current?.id === delivery.id ? 'current' : 'upcoming'
        return { ...delivery, status }
      }
      if (pathname === '/request_route') return [
        { position: delivery.pickupAddress, label: delivery.source },
        ...(intermediatePoints[delivery.id] ?? []),
        { position: delivery.shelter.location, label: delivery.shelter.name },
      ]
    }
  } else {
    const { requests, nextId } = stored(requestKey, { requests: initialRequests, nextId: 2 })
    if (pathname === '/saved_requests' && method === 'GET') return requests
    if (pathname === '/ongoing_requests' && method === 'GET') {
      const location = stored(profileKey, { shelterName: shelter.name, location: shelter.location })
      return {
        shelter: { shelterName: location.shelterName, location: location.location },
        requests: requests.map(({ id, items }) => ({
          id,
          itemCount: items.reduce((total, item) => total + BigInt(item.quantity), 0n).toString(),
        })),
      }
    }
    if (pathname === '/add_request' && method === 'POST') {
      const request = { id: nextId, items: body.items as Item[] }
      store(requestKey, { requests: [...requests, request], nextId: nextId + 1 })
      return request
    }
    if (pathname === '/remove_request' && method === 'DELETE') {
      const id = Number(searchParams.get('id'))
      store(requestKey, { requests: requests.filter((request) => request.id !== id), nextId })
      return { ok: true }
    }
  }

  throw new ApiError(404, 'No local test data for this request.')
}
