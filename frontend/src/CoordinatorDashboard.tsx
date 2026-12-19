import { useState, type FormEvent } from 'react'
import { api, dashboardRefreshMs, useServerData } from './api'

import { supplies, type Supply } from './supplies'

type RequestItem = { supply: Supply; quantity: number }
type SupplyRequest = { id: string; items: RequestItem[]; status: 'open' | 'pending' | 'assigned' | 'completed' }
type CollectionStore = { collectionId: string; storeName: string; location: string }
type OngoingRequests = {
  shelter: { shelterName: string; location: string } | null
  requests: { id: string; itemCount: string; deliveryStatus: 'ongoing' | 'upcoming' | null }[]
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
  open: 'Open',
  pending: 'Waiting for stock',
  assigned: 'Assigned',
  completed: 'Completed',
}

function RequestList({ requests, busy, onDelete }: {
  requests: SupplyRequest[]
  busy: boolean
  onDelete: (id: string) => void
}) {
  return (
    <ol className="request-list">
      {requests.map(({ id, items, status }) => (
        <li key={id}>
          <div className="saved-request-header">
            <h3>Request {requestLabel(id)}</h3>
            <button className="button secondary delete-request" type="button"
              aria-label={'Delete request ' + requestLabel(id)} disabled={busy || status === 'assigned'}
              onClick={() => onDelete(id)}>Delete</button>
          </div>
          <dl>
            {items.map(({ supply, quantity }) => (
              <div key={supply}>
                <dt>{supply}</dt>
                <dd>{quantity.toLocaleString()}</dd>
              </div>
            ))}
          </dl>
          <p className="supply-request-status">{requestStatusLabels[status]}</p>
        </li>
      ))}
    </ol>
  )
}

export default function CoordinatorDashboard() {
  const [quantities, setQuantities] = useState<Partial<Record<Supply, string>>>({})
  const { data: requests, setData: setSavedRequests, error, refresh: refreshSaved } = useServerData<SupplyRequest[]>('/saved_requests', dashboardRefreshMs)
  const { data: ongoing, error: ongoingError, refresh: refreshOngoing } = useServerData<OngoingRequests>('/ongoing_requests', dashboardRefreshMs)
  const { data: stores, error: storesError } = useServerData<CollectionStore[]>('/collection_stores')
  const [selectedStore, setSelectedStore] = useState('')
  const collectionId = selectedStore || (stores?.length === 1 ? stores[0].collectionId : '')
  const [completionStatus, setCompletionStatus] = useState('')
  const [status, setStatus] = useState('')
  const [deleteStatus, setDeleteStatus] = useState('')
  const [busy, setBusy] = useState(false)
  const newestFirst = requests?.slice().reverse() ?? []
  const pending = newestFirst.filter((request) => request.status === 'pending')
  const saved = newestFirst.filter((request) => request.status !== 'pending')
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
    if (!requests || !collectionId || busy) return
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
        body: JSON.stringify({ items: entries, collectionId }),
      })
      setSavedRequests((current) => [...(current ?? []), request])
      refreshSaved()
      refreshOngoing()
      setQuantities({})
      setStatus('Request saved.')
    } catch (failure) {
      setStatus(failure instanceof Error ? failure.message : 'The request could not be saved.')
    } finally {
      setBusy(false)
    }
  }

  async function completeRequest(id: string) {
    if (busy) return
    setBusy(true)
    setCompletionStatus('')
    try {
      const completed = await api<SupplyRequest>('/complete_shelter_delivery', {
        method: 'POST',
        body: JSON.stringify({ id }),
      })
      setSavedRequests((current) => current?.map((request) => request.id === id ? completed : request) ?? null)
      refreshSaved()
      refreshOngoing()
      setCompletionStatus('Request ' + requestLabel(id) + ' marked completed.')
    } catch (failure) {
      setCompletionStatus(failure instanceof Error ? failure.message : 'The delivery could not be completed.')
      refreshOngoing()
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
      refreshSaved()
      refreshOngoing()
      setDeleteStatus('Request ' + requestLabel(id) + ' deleted.')
    } catch (failure) {
      setDeleteStatus(failure instanceof Error ? failure.message : 'The request could not be deleted.')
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
        <h2 id="ongoing-heading">Ongoing requests</h2>
        {ongoing?.shelter && <p><strong>{ongoing.shelter.shelterName}</strong> · {ongoing.shelter.location}</p>}
        {ongoingError ? <p role="alert">{ongoingError}</p> : !ongoing ? (
          <p role="status">Loading ongoing requests…</p>
        ) : ongoing.requests.length === 0 ? <p>No ongoing requests.</p> : (
          <table className="ongoing-table">
            <thead>
              <tr><th scope="col">Request ID</th><th scope="col">Items requested</th><th scope="col">Delivery</th></tr>
            </thead>
            <tbody>
              {ongoing.requests.slice().reverse().map(({ id, itemCount, deliveryStatus }) => (
                <tr key={id}>
                  <th scope="row">{requestLabel(id)}</th>
                  <td>{BigInt(itemCount).toLocaleString()}</td>
                  <td>{deliveryStatus === 'ongoing' ? (
                    <button className="button complete-delivery" type="button" disabled={busy}
                      onClick={() => completeRequest(id)}>Mark completed</button>
                  ) : deliveryStatus === 'upcoming' ? 'Upcoming' : 'Awaiting delivery'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
        <div className="form-status" role="status">{completionStatus}</div>
      </section>
      <section className="page-card dashboard-card ongoing-requests" aria-labelledby="pending-heading">
        <h2 id="pending-heading">Pending requests</h2>
        {pending.length > 0
          ? <RequestList requests={pending} busy={busy} onDelete={deleteRequest} />
          : <p>No requests are waiting for stock.</p>}
      </section>
      <div className="dashboard-panels">
        <section className="page-card dashboard-card" aria-labelledby="request-heading">
          <h2 id="request-heading">Request winter supplies</h2>
          <p>Select what your shelter needs and enter a quantity for each item.</p>
          <form onSubmit={addRequest}>
            <label>
              Collection store
              <select required value={collectionId} disabled={busy || !stores?.length}
                onChange={(event) => setSelectedStore(event.target.value)}>
                <option value="" disabled>Choose a collection store</option>
                {stores?.map((store) => (
                  <option key={store.collectionId} value={store.collectionId}>{store.storeName} · {store.location}</option>
                ))}
              </select>
            </label>
            {storesError && <p role="alert">{storesError}</p>}
            {stores?.length === 0 && <p>No collection stores are registered yet.</p>}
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
            <button className="button primary supply-submit" type="submit" disabled={!hasSelection || !collectionId || busy}>Add request</button>
            <div className="form-status" role="status">{status}</div>
          </form>
        </section>
        <section className="page-card dashboard-card" aria-labelledby="saved-requests-heading">
          <h2 id="saved-requests-heading">Saved requests</h2>
          {saved.length > 0
            ? <RequestList requests={saved} busy={busy} onDelete={deleteRequest} />
            : <p>No saved requests.</p>}
        </section>
      </div>
      <div className="delete-status" role="status">{deleteStatus}</div>
    </div>
  )
}
