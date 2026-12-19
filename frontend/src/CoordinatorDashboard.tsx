import { useState, type FormEvent } from 'react'
import { api, dashboardRefreshMs, useServerData } from './api'

const supplies = [
  'Blankets',
  'Winter jackets',
  'Sweaters',
  'Thermal clothing',
  'Winter socks',
  'Gloves',
  'Warm hats',
  'Scarves',
  'Winter boots',
  'Sleeping bags',
] as const

type Supply = (typeof supplies)[number]
type RequestItem = { supply: Supply; quantity: number }
type SupplyRequest = { id: string; items: RequestItem[]; status: 'open' | 'assigned' | 'completed' }
type OngoingRequests = {
  shelter: { shelterName: string; location: string } | null
  requests: { id: string; itemCount: string }[]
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


export default function CoordinatorDashboard() {
  const [quantities, setQuantities] = useState<Partial<Record<Supply, string>>>({})
  const { data: requests, setData: setSavedRequests, error } = useServerData<SupplyRequest[]>('/saved_requests')
  const { data: ongoing, error: ongoingError, refresh: refreshOngoing } = useServerData<OngoingRequests>('/ongoing_requests', dashboardRefreshMs)
  const [status, setStatus] = useState('')
  const [deleteStatus, setDeleteStatus] = useState('')
  const [busy, setBusy] = useState(false)
  const newestFirst = requests?.slice().reverse() ?? []
  const hasSelection = supplies.some((supply) => quantities[supply] !== undefined)

  function toggleSupply(supply: Supply, selected: boolean) {
    setStatus('')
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
      setStatus('Select at least one supply and enter a positive whole number for each.')
      return
    }

    setBusy(true)
    try {
      const request = await api<SupplyRequest>('/add_request', {
        method: 'POST',
        body: JSON.stringify({ items: entries }),
      })
      setSavedRequests((current) => [...(current ?? []), request])
      refreshOngoing()
      setQuantities({})
      setStatus('Request saved.')
    } catch (failure) {
      setStatus(failure instanceof Error ? failure.message : 'The request could not be saved.')
    } finally {
      setBusy(false)
    }
  }

  async function deleteRequest(id: string) {
    if (busy) return
    setBusy(true)
    try {
      await api('/remove_request?' + new URLSearchParams({ id: String(id) }), { method: 'DELETE' })
      setSavedRequests((current) => current?.filter((request) => request.id !== id) ?? [])
      refreshOngoing()
      setDeleteStatus('Request ' + requestLabel(id) + ' deleted.')
    } catch (failure) {
      setDeleteStatus(failure instanceof Error ? failure.message : 'The request could not be deleted.')
    } finally {
      setBusy(false)
    }
  }

  if (error) return <div className="dashboard"><h1>Shelter Coordinator dashboard</h1><p role="alert">{error}</p></div>
  if (!requests) return <div className="dashboard"><h1>Shelter Coordinator dashboard</h1><p role="status">Loading requests…</p></div>

  return (
    <div className="dashboard">
      <h1>Shelter Coordinator dashboard</h1>
      <section className="page-card dashboard-card ongoing-requests" aria-labelledby="ongoing-heading">
        <h2 id="ongoing-heading">Ongoing requests</h2>
        <p>Totals reflect the items requested for delivery. Live delivery status is unavailable.</p>
        {ongoing?.shelter && <p><strong>{ongoing.shelter.shelterName}</strong> · {ongoing.shelter.location}</p>}
        {ongoingError ? <p role="alert">{ongoingError}</p> : !ongoing ? (
          <p role="status">Loading ongoing requests…</p>
        ) : ongoing.requests.length === 0 ? <p>No ongoing requests.</p> : (
          <table className="ongoing-table">
            <thead>
              <tr><th scope="col">Request ID</th><th scope="col">Items requested</th></tr>
            </thead>
            <tbody>
              {ongoing.requests.slice().reverse().map(({ id, itemCount }) => (
                <tr key={id}>
                  <th scope="row">{requestLabel(id)}</th>
                  <td>{BigInt(itemCount).toLocaleString()}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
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
                            setStatus('')
                          }}
                        />
                      </label>
                    )}
                  </div>
                )
              })}
            </fieldset>
            <button className="button primary supply-submit" type="submit" disabled={!hasSelection || busy}>Add request</button>
            <div className="form-status" role="status">{status}</div>
          </form>
        </section>
        <section className="page-card dashboard-card" aria-labelledby="saved-requests-heading">
          <h2 id="saved-requests-heading">Saved requests</h2>
          {newestFirst.length === 0 ? <p>No requests yet.</p> : (
            <ol className="request-list">
              {newestFirst.map(({ id, items, status: requestStatus }) => (
                <li key={id}>
                  <div className="saved-request-header">
                    <h3>Request {requestLabel(id)}</h3>
                    <button
                      className="button secondary delete-request"
                      type="button"
                      aria-label={'Delete request ' + requestLabel(id)}
                      disabled={busy || requestStatus === 'assigned'}
                      onClick={() => deleteRequest(id)}
                    >Delete</button>
                  </div>
                  <dl>
                    {items.map(({ supply, quantity }) => (
                      <div key={supply}>
                        <dt>{supply}</dt>
                        <dd>{quantity}</dd>
                      </div>
                    ))}
                  </dl>
                  <p className="supply-request-status">{requestStatus === 'assigned' ? 'Assigned' : requestStatus === 'completed' ? 'Completed' : 'Open'}</p>
                  {requestStatus === 'open' && (
                    <AssignmentForm requestId={id} onAssigned={() => {
                      setSavedRequests((current) => current?.map((request) => request.id === id ? { ...request, status: 'assigned' } : request) ?? [])
                      refreshOngoing()
                    }} />
                  )}
                </li>
              ))}
            </ol>
          )}
          <div className="delete-status" role="status">{deleteStatus}</div>
        </section>
      </div>
    </div>
  )
}

function AssignmentForm({ requestId, onAssigned }: { requestId: string; onAssigned: () => void }) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  async function assign(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    const fields = new FormData(event.currentTarget)
    setBusy(true)
    setError('')
    try {
      await api('/assign_delivery', {
        method: 'POST',
        body: JSON.stringify({
          requestId,
          volunteerEmail: fields.get('volunteerEmail'),
          source: fields.get('source'),
          pickupAddress: fields.get('pickupAddress'),
          distance: fields.get('distance'),
        }),
      })
      onAssigned()
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Could not assign the delivery.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <details className="assignment-form">
      <summary>Assign delivery</summary>
      <form onSubmit={assign}>
        <label>Volunteer email<input name="volunteerEmail" type="email" required disabled={busy} /></label>
        <label>Pickup name<input name="source" required maxLength={100} disabled={busy} /></label>
        <label>Pickup address<input name="pickupAddress" required maxLength={250} disabled={busy} /></label>
        <label>Estimated distance (km)<input name="distance" type="number" min={0} max={50000} step=".01" required disabled={busy} /></label>
        <button className="button primary" type="submit" disabled={busy}>{busy ? 'Assigning…' : 'Assign delivery'}</button>
        {error && <p role="alert">{error}</p>}
      </form>
    </details>
  )
}
