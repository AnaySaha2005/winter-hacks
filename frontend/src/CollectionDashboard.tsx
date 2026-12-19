import { useState, type FormEvent } from 'react'
import { api, dashboardRefreshMs, useServerData } from './api'
import CollectionDeliveries from './CollectionDeliveries'
import DetailList from './DetailList'
import type { CollectionProfile } from './profileCache'
import { supplies, type Supply } from './supplies'

type StockItem = { supply: Supply; quantity: number; reserved: number; available: number }
type Inventory = { collectionId: string; items: StockItem[] }

export default function CollectionDashboard({ collection }: { collection: CollectionProfile | null }) {
  const { data, setData, error, refresh } = useServerData<Inventory>('/inventory', dashboardRefreshMs)
  const [supply, setSupply] = useState<Supply | ''>('')
  const [quantity, setQuantity] = useState('')
  const [busy, setBusy] = useState(false)
  const [notice, setNotice] = useState('')

  function selectSupply(selected: Supply | '') {
    setSupply(selected)
    const item = data?.items.find((stock) => stock.supply === selected)
    setQuantity(item ? String(item.quantity) : '')
    setNotice('')
  }

  async function saveItem(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!supply || !quantity.trim() || busy) return
    const amount = Number(quantity)
    if (!Number.isSafeInteger(amount) || amount < 0) {
      setNotice('Enter a quantity of zero or a positive whole number.')
      return
    }

    setBusy(true)
    setNotice('')
    try {
      const item = await api<StockItem>('/inventory', {
        method: 'PUT', body: JSON.stringify({ supply, quantity: amount }),
      })
      setData((current) => current && {
        ...current,
        items: [...current.items.filter((stock) => stock.supply !== item.supply), item]
          .sort((left, right) => left.supply.localeCompare(right.supply)),
      })
      refresh()
      setNotice(item.supply + ' inventory saved.')
    } catch (failure) {
      setNotice(failure instanceof Error ? failure.message : 'Could not save inventory.')
    } finally {
      setBusy(false)
    }
  }

  async function removeItem(item: Supply) {
    if (busy) return
    setBusy(true)
    setNotice('')
    try {
      await api('/inventory?' + new URLSearchParams({ supply: item }), { method: 'DELETE' })
      setData((current) => current && { ...current, items: current.items.filter((stock) => stock.supply !== item) })
      if (supply === item) selectSupply('')
      refresh()
      setNotice(item + ' removed from inventory.')
    } catch (failure) {
      setNotice(failure instanceof Error ? failure.message : 'Could not remove inventory.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="dashboard">
      <h1>Collection Coordinator dashboard</h1>
      <section className="page-card dashboard-card ongoing-requests">
        <h2>Store details</h2>
        {(collection || data) && (
          <div className="dash-facts">
            <DetailList wide items={[
              ...(collection ? [
                { label: 'Collection site', value: collection.storeName },
                { label: 'Address', value: collection.location },
                { label: 'Coordinator', value: collection.coordinatorName },
              ] : []),
              { label: 'Collection ID', value: <code className="collection-id">{data?.collectionId ?? collection?.collectionId}</code> },
            ]} />
          </div>
        )}
        <a className="button secondary" href="/profile">Edit store details</a>
      </section>
      <CollectionDeliveries />
      <div className="dashboard-panels">
        <section className="page-card dashboard-card">
          <h2>Update inventory</h2>
          <p>Enter the total number physically in stock. Ongoing and upcoming deliveries are reserved from that total.</p>
          <form onSubmit={saveItem}>
            <label>
              Supply
              <select required value={supply} disabled={!data || busy} onChange={(event) => selectSupply(event.target.value as Supply | '')}>
                <option value="" disabled>Choose a supply</option>
                {supplies.map((option) => <option key={option}>{option}</option>)}
              </select>
            </label>
            <label>
              Quantity in stock
              <input type="number" min={0} max={Number.MAX_SAFE_INTEGER} step={1} required value={quantity}
                onChange={(event) => setQuantity(event.target.value)} disabled={!data || busy} />
            </label>
            <button className="button primary" type="submit" disabled={!data || busy}>Save inventory</button>
          </form>
          <div className="form-status" role="status">{notice}</div>
        </section>
        <section className="page-card dashboard-card">
          <h2>Inventory</h2>
          {error && <p role="alert">{error}</p>}
          {!error && !data && <p role="status">Loading inventory…</p>}
          {data && (data.items.length > 0 ? (
            <ul className="request-list">
              {data.items.map((item) => (
                <li key={item.supply}>
                  <div className="saved-request-header">
                    <h3>Supply: {item.supply}</h3>
                    <button className="button secondary delete-request" type="button" disabled={busy || item.reserved > 0}
                      aria-label={'Remove ' + item.supply} onClick={() => removeItem(item.supply)}>Remove</button>
                  </div>
                  <DetailList wide items={[
                    { label: 'In stock', value: item.quantity.toLocaleString() },
                    { label: 'Reserved', value: item.reserved.toLocaleString() },
                    { label: 'Available', value: <strong>{item.available.toLocaleString()}</strong> },
                  ]} />
                </li>
              ))}
            </ul>
          ) : <p>No inventory items yet.</p>)}
        </section>
      </div>
    </div>
  )
}
