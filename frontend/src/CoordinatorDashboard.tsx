import { useEffect, useState, type FormEvent } from 'react'
import toast from 'react-hot-toast'
import { api, dashboardRefreshMs, useServerData } from './api'
import DetailList from './DetailList'
import { deliveryPath } from './route_planner/deliveryPath'

import { supplies, type Supply } from './supplies'

type RequestItem = { supply: Supply; quantity: number }
type PendingReason = 'queued' | 'insufficient_stock' | 'no_road_route' | 'no_volunteer'
type SupplyRequest = {
  id: string
  items: RequestItem[]
  status: 'open' | 'pending' | 'assigned' | 'completed'
  pendingReason?: PendingReason
  retryAt?: number
}
type OngoingRequests = {
  shelter: { shelterName: string; location: string } | null
  requests: { id: string; itemCount: string; deliveryStatus: 'ongoing' | 'upcoming' | null; collectionStore?: string }[]
}

function isRequestItem(value: unknown): value is RequestItem {
  if (!value || typeof value !== 'object') return false
  const { supply, quantity } = value as Partial<RequestItem>
  return supplies.some((item) => item === supply)
    && typeof quantity === 'number'
    && Number.isSafeInteger(quantity)
    && quantity > 0
}

function requestLabel(id: string) {
  return '#' + id.slice(0, 8).toUpperCase()
}


const requestStatusLabels = {
  open: 'Scheduled',
  pending: 'Waiting for stock',
  assigned: 'Assigned',
  completed: 'Completed',
}

const pendingLabels: Record<PendingReason, string> = {
  queued: 'Finding a collection store…',
  insufficient_stock: 'Waiting for stock',
  no_road_route: 'No driving route found',
  no_volunteer: 'Waiting for a volunteer',
}

function RequestList({ requests, busy, onDelete, onRetry }: {
  requests: SupplyRequest[]
  busy: boolean
  onDelete: (id: string) => void
  onRetry?: (id: string) => void
}) {
  const [now, setNow] = useState(Date.now)
  const hasCoolingDown = requests.some(({ retryAt }) => retryAt !== undefined && retryAt > now)

  useEffect(() => {
    if (!hasCoolingDown) return
    const timer = window.setInterval(() => setNow(Date.now()), 1000)
    return () => window.clearInterval(timer)
  }, [hasCoolingDown])

  return (
    <ol className="request-list">
      {requests.map(({ id, items, status, pendingReason, retryAt }) => {
        const seconds = Math.max(0, Math.ceil(((retryAt ?? now) - now) / 1000))
        const remaining = Math.floor(seconds / 60) + ':' + String(seconds % 60).padStart(2, '0')
        return (
          <li key={id}>
            <div className="saved-request-header">
              <h3>Request ID: {requestLabel(id)}</h3>
              <div className="saved-request-actions">
                {onRetry && retryAt !== undefined && (
                  <button className="button secondary" type="button" disabled={busy || seconds > 0}
                    onClick={() => onRetry(id)}>{seconds > 0 ? 'Retry in ' + remaining : 'Retry'}</button>
                )}
                <button className="button secondary delete-request" type="button"
                  aria-label={'Delete request ' + requestLabel(id)} disabled={busy || status === 'assigned'}
                  onClick={() => onDelete(id)}>Delete</button>
              </div>
            </div>
            <DetailList items={[
              { label: 'Status', value: status === 'pending' && pendingReason ? pendingLabels[pendingReason] : requestStatusLabels[status] },
            ]} />
            <div className="supply-details">
              <h4>Requested supplies</h4>
              <DetailList wide items={items.map(({ supply, quantity }) => ({ label: supply, value: quantity.toLocaleString() }))} />
            </div>
          </li>
        )
      })}
    </ol>
  )
}

export default function CoordinatorDashboard() {
  const [quantities, setQuantities] = useState<Partial<Record<Supply, string>>>({})
  const { data: requests, setData: setSavedRequests, error, refresh: refreshSaved } = useServerData<SupplyRequest[]>('/saved_requests', dashboardRefreshMs)
  const { data: ongoing, error: ongoingError, refresh: refreshOngoing } = useServerData<OngoingRequests>('/ongoing_requests', dashboardRefreshMs)
  const [busy, setBusy] = useState(false)
  const newestFirst = requests?.slice().reverse() ?? []
  const pending = newestFirst.filter((request) => request.status === 'pending')
  const saved = newestFirst.filter((request) => request.status !== 'pending')
  const hasSelection = supplies.some((supply) => quantities[supply] !== undefined)

  function toggleSupply(supply: Supply, selected: boolean) {
    setQuantities((current) => {
      const next = { ...current }
      if (selected) next[supply] = ''
      else delete next[supply]
      return next
    })
  }

  async function addRequest(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!requests || busy) return
    const entries = supplies.flatMap((supply) => {
      const value = quantities[supply]
      return value === undefined ? [] : [{ supply, quantity: Number(value) }]
    })

    if (!entries.length || !entries.every(isRequestItem)) {
      toast.error('Select at least one supply and enter a positive whole number for each.')
      return
    }

    setBusy(true)
    try {
      const request = await api<SupplyRequest>('/add_request', {
        method: 'POST',
        body: JSON.stringify({ items: entries }),
      })
      setSavedRequests((current) => [...(current ?? []), request])
      refreshSaved()
      refreshOngoing()
      setQuantities({})
      toast.success('Request submitted for matching.')
    } catch (failure) {
      toast.error(failure instanceof Error ? failure.message : 'The request could not be saved.')
    } finally {
      setBusy(false)
    }
  }

  async function retryRequest(id: string) {
    if (busy) return
    setBusy(true)
    try {
      const updated = await api<SupplyRequest>('/retry_request', {
        method: 'POST',
        body: JSON.stringify({ id }),
      })
      setSavedRequests((current) => current?.map((request) => request.id === id ? updated : request) ?? null)
      toast.success('Retry queued for request ' + requestLabel(id) + '.')
    } catch (failure) {
      toast.error(failure instanceof Error ? failure.message : 'The request could not be retried.')
    } finally {
      refreshSaved()
      refreshOngoing()
      setBusy(false)
    }
  }

  async function deleteRequest(id: string) {
    if (busy) return
    setBusy(true)
    try {
      await api('/remove_request?' + new URLSearchParams({ id: String(id) }), { method: 'DELETE' })
      setSavedRequests((current) => current?.filter((request) => request.id !== id) ?? [])
      refreshSaved()
      refreshOngoing()
      toast.success('Request ' + requestLabel(id) + ' deleted.')
    } catch (failure) {
      toast.error(failure instanceof Error ? failure.message : 'The request could not be deleted.')
    } finally {
      setBusy(false)
    }
  }

  if (error && !requests) return <div className="dashboard"><h1>Shelter Coordinator dashboard</h1><p role="alert">{error}</p></div>
  if (!requests) return <div className="dashboard"><h1>Shelter Coordinator dashboard</h1><p role="status">Loading requests…</p></div>

  return (
    <div className="dashboard">
      <h1>Shelter Coordinator dashboard</h1>
      {error && <p role="alert">{error}</p>}
      <section className="page-card dashboard-card ongoing-requests" aria-labelledby="ongoing-heading">
        <h2 id="ongoing-heading">Ongoing and upcoming deliveries</h2>
        {ongoing?.shelter && (
          <div className="dash-facts">
            <DetailList wide items={[
              { label: 'Shelter', value: ongoing.shelter.shelterName },
              { label: 'Address', value: ongoing.shelter.location },
            ]} />
          </div>
        )}
        {ongoingError ? <p role="alert">{ongoingError}</p> : !ongoing ? (
          <p role="status">Loading ongoing requests…</p>
        ) : ongoing.requests.length === 0 ? <p>No ongoing requests.</p> : (
          <ol className="request-list">
            {ongoing.requests.slice().reverse().map(({ id, itemCount, deliveryStatus, collectionStore }) => {
              const details = <DetailList wide items={[
                { label: 'Request ID', value: requestLabel(id) },
                { label: 'Items requested', value: BigInt(itemCount).toLocaleString() },
                ...(collectionStore ? [{ label: 'Collection site', value: collectionStore }] : []),
                { label: 'Status', value: deliveryStatus === 'ongoing' ? 'Ongoing' : deliveryStatus === 'upcoming' ? 'Upcoming' : 'Awaiting delivery' },
              ]} />
              return (
                <li key={id}>
                  {deliveryStatus ? (
                    <a className="delivery-request-link" href={deliveryPath(id)}>
                      {details}
                      <span className="delivery-map-link">View delivery map <span aria-hidden="true">→</span></span>
                    </a>
                  ) : details}
                </li>
              )
            })}
          </ol>
        )}
      </section>
      <section className="page-card dashboard-card ongoing-requests" aria-labelledby="pending-heading">
        <h2 id="pending-heading">Pending requests</h2>
        {pending.length > 0
          ? <RequestList requests={pending} busy={busy} onDelete={deleteRequest} onRetry={retryRequest} />
          : <p>No pending requests.</p>}
      </section>
      <div className="dashboard-panels">
        <section className="page-card dashboard-card" aria-labelledby="request-heading">
          <h2 id="request-heading">Request winter supplies</h2>
          <p>Select what your shelter needs and enter a quantity for each item.</p>
          <form onSubmit={addRequest}>
            <fieldset className="supply-list" disabled={busy}>
              <legend>Winter supplies</legend>
              {supplies.map((supply) => {
                const quantity = quantities[supply]
                const selected = quantity !== undefined
                return (
                  <div className="supply-row" key={supply}>
                    <label className="supply-choice">
                      <input type="checkbox" checked={selected} onChange={(event) => toggleSupply(supply, event.target.checked)} />
                      {supply}
                    </label>
                    {selected && (
                      <label className="supply-quantity">
                        <span>Qty</span>
                        <input
                          aria-label={'Quantity for ' + supply.toLowerCase()}
                          type="number"
                          inputMode="numeric"
                          min={1}
                          max={Number.MAX_SAFE_INTEGER}
                          step={1}
                          required
                          value={quantity}
                          onChange={(event) => {
                            const value = event.target.value
                            setQuantities((current) => ({ ...current, [supply]: value }))
                                                  }}
                        />
                      </label>
                    )}
                  </div>
                )
              })}
            </fieldset>
            <button className="button primary supply-submit" type="submit" disabled={!hasSelection || busy}>Add request</button>
          </form>
        </section>
        <section className="page-card dashboard-card" aria-labelledby="saved-requests-heading">
          <h2 id="saved-requests-heading">Saved requests</h2>
          {saved.length > 0
            ? <RequestList requests={saved} busy={busy} onDelete={deleteRequest} />
            : <p>No saved requests.</p>}
        </section>
      </div>
    </div>
  )
}
