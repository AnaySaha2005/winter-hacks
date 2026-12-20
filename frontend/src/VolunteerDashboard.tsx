import { useState } from 'react'
import toast from 'react-hot-toast'
import { api, dashboardRefreshMs, useServerData } from './api'
import DetailList from './DetailList'
import { deliveryPath } from './route_planner/deliveryPath'

type Delivery = {
  id: string
  distance: number | null
  source: string
  pickupAddress: string
  shelter: { name: string; location: string }
}

export type CurrentDelivery = Delivery & { items: { supply: string; quantity: number }[] }
type Deliveries = { current: CurrentDelivery | null; upcoming: Delivery[]; completed: Delivery[] }

export function DeliveryStops({ delivery }: { delivery: Delivery }) {
  return (
    <DetailList wide items={[
      { label: 'Collection site', value: delivery.source },
      { label: 'Pickup address', value: delivery.pickupAddress },
      { label: 'Shelter', value: delivery.shelter.name },
      { label: 'Shelter address', value: delivery.shelter.location },
      ...(delivery.distance === null ? [] : [{ label: 'Assigned driving distance', value: delivery.distance + ' km' }]),
    ]} />
  )
}

function DeliveryRequestLink({ delivery }: { delivery: Delivery }) {
  return (
    <a className="delivery-card delivery-request-link" href={deliveryPath(delivery.id)}>
      <div className="delivery-card-header">
        <h3>Request ID: {delivery.id}</h3>
        <span>View delivery map <span aria-hidden="true">→</span></span>
      </div>
      <DeliveryStops delivery={delivery} />
    </a>
  )
}

function DeliveryList({ deliveries, emptyMessage }: { deliveries: Delivery[]; emptyMessage: string }) {
  if (!deliveries.length) return <p>{emptyMessage}</p>
  return (
    <ul className="delivery-list upcoming-delivery-list">
      {deliveries.map((delivery) => (
        <li key={delivery.id}>
          <DeliveryRequestLink delivery={delivery} />
        </li>
      ))}
    </ul>
  )
}

export function CompleteDeliveryButton({ id, onCompleted }: { id: string; onCompleted: (deliveries: Deliveries) => void }) {
  const [completing, setCompleting] = useState(false)

  async function markCompleted() {
    setCompleting(true)
    try {
      const deliveries = await api<Deliveries>('/complete_delivery', { method: 'POST', body: JSON.stringify({ id }) })
      toast.success('Delivery marked completed.')
      onCompleted(deliveries)
    } catch (failure) {
      toast.error(failure instanceof Error ? failure.message : 'Could not complete the delivery.')
    } finally {
      setCompleting(false)
    }
  }

  return (
    <div className="delivery-actions">
      <button className="button complete-delivery" type="button" disabled={completing} onClick={markCompleted}>
        {completing ? 'Marking completed…' : 'Mark completed'}
      </button>
    </div>
  )
}

export default function VolunteerDashboard() {
  const { data, setData, error, refresh } = useServerData<Deliveries>('/volunteer_requests', dashboardRefreshMs)

  if (error && !data) return <div className="dashboard"><h1>Volunteer dashboard</h1><p role="alert">{error}</p></div>
  if (!data) return <div className="dashboard"><h1>Volunteer dashboard</h1><p role="status">Loading deliveries…</p></div>
  const { current: currentDelivery, upcoming, completed = [] } = data

  return (
    <div className="dashboard">
      <h1>Volunteer dashboard</h1>
      {error && <p role="alert">{error}</p>}
      <section className="page-card dashboard-card ongoing-requests" aria-labelledby="current-delivery-heading">
        <h2 id="current-delivery-heading">Current delivery</h2>
        {currentDelivery ? (
          <>
            <DeliveryRequestLink delivery={currentDelivery} />
            <CompleteDeliveryButton id={currentDelivery.id} onCompleted={(updated) => {
              setData(updated)
              refresh()
            }} />
          </>
        ) : <p>No current request.</p>}
      </section>
      <section className="page-card dashboard-card ongoing-requests" aria-labelledby="upcoming-deliveries-heading">
        <h2 id="upcoming-deliveries-heading">Upcoming deliveries</h2>
        <DeliveryList deliveries={upcoming} emptyMessage="No upcoming requests." />
      </section>
      <section className="page-card dashboard-card ongoing-requests" aria-labelledby="completed-deliveries-heading">
        <h2 id="completed-deliveries-heading">Completed deliveries</h2>
        <DeliveryList deliveries={completed} emptyMessage="No completed deliveries yet." />
      </section>
    </div>
  )
}
