import { useState } from 'react'
import { api, dashboardRefreshMs, useServerData } from './api'
import DetailList from './DetailList'
import DeliveryRoutePanel, { type RoutePoint } from './route_planner/DeliveryRoutePanel'

type Delivery = {
  id: string
  distance: number
  source: string
  pickupAddress: string
  shelter: { name: string; location: string }
}

type CurrentDelivery = Delivery & { items: { supply: string; quantity: number }[] }
type DeliveryDetails = CurrentDelivery & { status: 'current' | 'upcoming' | 'completed' }
type Deliveries = { current: CurrentDelivery | null; upcoming: Delivery[]; completed: Delivery[] }

export const requestPathPrefix = '/dashboard/requests/'

function DeliveryStops({ delivery }: { delivery: Delivery }) {
  return (
    <DetailList wide items={[
      { label: 'Collection site', value: delivery.source },
      { label: 'Pickup address', value: delivery.pickupAddress },
      { label: 'Shelter', value: delivery.shelter.name },
      { label: 'Shelter address', value: delivery.shelter.location },
      { label: 'Estimated driving distance', value: delivery.distance + ' km' },
    ]} />
  )
}

function DeliveryRequestLink({ delivery }: { delivery: Delivery }) {
  return (
    <a className="delivery-card delivery-request-link" href={requestPathPrefix + encodeURIComponent(delivery.id)}>
      <div className="delivery-card-header">
        <h3>Request ID: {delivery.id}</h3>
        <span>View request <span aria-hidden="true">→</span></span>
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

function CompleteDeliveryButton({ id, onCompleted }: { id: string; onCompleted: (deliveries: Deliveries) => void }) {
  const [completing, setCompleting] = useState(false)
  const [error, setError] = useState('')

  async function markCompleted() {
    setCompleting(true)
    setError('')
    try {
      const deliveries = await api<Deliveries>('/complete_delivery', { method: 'POST', body: JSON.stringify({ id }) })
      onCompleted(deliveries)
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : 'Could not complete the delivery.')
    } finally {
      setCompleting(false)
    }
  }

  return (
    <>
      <div className="delivery-actions">
        <button className="button complete-delivery" type="button" disabled={completing} onClick={markCompleted}>
          {completing ? 'Marking completed…' : 'Mark completed'}
        </button>
      </div>
      {error && <p role="alert">{error}</p>}
    </>
  )
}

export default function VolunteerDashboard() {
  const { data, setData, error, refresh } = useServerData<Deliveries>('/volunteer_requests', dashboardRefreshMs)
  const [status, setStatus] = useState('')

  if (error && !data) return <div className="dashboard"><h1>Volunteer dashboard</h1><p role="alert">{error}</p></div>
  if (!data) return <div className="dashboard"><h1>Volunteer dashboard</h1><p role="status">Loading deliveries…</p></div>
  const { current: currentDelivery, upcoming, completed = [] } = data

  return (
    <div className="dashboard">
      <h1>Volunteer dashboard</h1>
      {error && <p role="alert">{error}</p>}
      <section className="page-card dashboard-card ongoing-requests" aria-labelledby="current-delivery-heading">
        <h2 id="current-delivery-heading">Current request</h2>
        {currentDelivery ? (
          <>
            <DeliveryRequestLink delivery={currentDelivery} />
            <CompleteDeliveryButton id={currentDelivery.id} onCompleted={(updated) => {
              setData(updated)
              refresh()
              setStatus('Delivery ' + currentDelivery.id + ' marked completed.')
            }} />
          </>
        ) : <p>No current request.</p>}
        <div className="delivery-status" role="status">{status}</div>
      </section>
      <section className="page-card dashboard-card ongoing-requests" aria-labelledby="upcoming-deliveries-heading">
        <h2 id="upcoming-deliveries-heading">Upcoming requests</h2>
        <DeliveryList deliveries={upcoming} emptyMessage="No upcoming requests." />
      </section>
      <section className="page-card dashboard-card ongoing-requests" aria-labelledby="completed-deliveries-heading">
        <h2 id="completed-deliveries-heading">Completed deliveries</h2>
        <DeliveryList deliveries={completed} emptyMessage="No completed deliveries yet." />
      </section>
    </div>
  )
}

export function VolunteerRequestPage({ requestId }: { requestId: string }) {
  const query = '?' + new URLSearchParams({ id: requestId })
  const { data, error } = useServerData<DeliveryDetails>('/volunteer_request' + query)
  const { data: points, error: pointsError } = useServerData<RoutePoint[]>('/request_route' + query)

  if (error) return <div className="dashboard"><h1>Delivery request</h1><p role="alert">{error}</p></div>
  if (!data) return <div className="dashboard"><h1>Delivery request</h1><p role="status">Loading delivery…</p></div>
  return <VolunteerRouteDetails delivery={data} points={points} pointsError={pointsError} />
}

function VolunteerRouteDetails({ delivery, points, pointsError }: {
  delivery: DeliveryDetails
  points: RoutePoint[] | null
  pointsError?: string
}) {
  return (
    <div className="dashboard">
      <a className="back-to-dashboard" href="/dashboard">← Back to dashboard</a>
      <h1>Delivery request</h1>
      <section className="page-card dashboard-card ongoing-requests" aria-labelledby="delivery-info-heading">
        <h2 id="delivery-info-heading">Delivery information</h2>
        <div className="dash-facts">
          <DetailList wide items={[
            { label: 'Request ID', value: delivery.id },
            { label: 'Status', value: { current: 'Ongoing', upcoming: 'Upcoming', completed: 'Completed' }[delivery.status] },
          ]} />
        </div>
        <DeliveryStops delivery={delivery} />
        {delivery.items.length > 0 && (
          <>
            <h3 className="route-stops-heading">Supplies</h3>
            <DetailList wide items={delivery.items.map(({ supply, quantity }) => ({
              label: supply, value: quantity.toLocaleString(),
            }))} />
          </>
        )}
        {delivery.status === 'current' && (
          <CompleteDeliveryButton id={delivery.id} onCompleted={() => window.location.replace('/dashboard')} />
        )}
      </section>
      <DeliveryRoutePanel requestId={delivery.id} points={points} pointsError={pointsError} />
    </div>
  )
}
