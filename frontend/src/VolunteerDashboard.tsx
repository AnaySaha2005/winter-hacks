import { lazy, Suspense, useEffect, useState } from 'react'
import { calculateDeliveryRoute, locationConfig, type DeliveryRoute } from './amazonLocation'
import DetailList from './DetailList'

import { api, dashboardRefreshMs, useServerData } from './api'

const AwsRouteMap = lazy(() => import('./AwsRouteMap'))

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

type RoutePoint = { position: string; label: string }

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
  const [route, setRoute] = useState<DeliveryRoute | null>(null)
  const [summary, setSummary] = useState('')
  const [checks, setChecks] = useState<RoutePoint[]>([])
  const [routeError, setRouteError] = useState('')
  const validPoints = Array.isArray(points) && points.length >= 2 && points.every((point) =>
    point && typeof point.position === 'string' && Boolean(point.position.trim()) && typeof point.label === 'string',
  )
  const waypoints = checks.length ? checks : validPoints ? points.slice(1, -1) : []

  useEffect(() => {
    if (!points || !validPoints) return
    const origin = points[0].position
    const destination = points[points.length - 1].position
    const controller = new AbortController()
    setRoute(null)
    setRouteError('')
    setChecks([])
    setSummary('')
    api<{ mode:string; distance_m:number; shortest:{distance_m:number}; score:number; route:DeliveryRoute;
      checkpoints:{at_m:number; coordinates:[number, number]; air:number|null; nearest_station_m:number|null}[] }>(
      '/route_plan?' + new URLSearchParams({id:delivery.id}), {signal:controller.signal}
    ).then(async plan => {
      if (controller.signal.aborted) return
      if (plan.mode === 'aws_distance') {
        if (!locationConfig) return
        const standard = await calculateDeliveryRoute(locationConfig, origin, destination,
          points.slice(1,-1).map(p => p.position), controller.signal)
        if (!controller.signal.aborted) setRoute(standard)
        return
      }
      setRoute(plan.route)
      setSummary([plan.mode.replaceAll('_',' '), (plan.distance_m/1000).toFixed(2)+' km',
        'Shortest '+(plan.shortest.distance_m/1000).toFixed(2)+' km', 'Score '+plan.score.toFixed(3),
        '© OpenStreetMap contributors'].join(' · '))
      setChecks(plan.checkpoints.slice(1,-1).map(c => ({
        label: c.at_m/1000+' km',
        position: [c.coordinates[1].toFixed(5),c.coordinates[0].toFixed(5)].join(', ') +
          (c.air === null ? '' : ' · estimate '+c.air+' · nearest station '+c.nearest_station_m+' m')
      })))
    }).catch((error: unknown) => {
      if (!controller.signal.aborted) {
        setRouteError(error instanceof Error ? error.message : 'Unable to load the delivery route.')
      }
    })
    return () => controller.abort()
  }, [points, validPoints, delivery.id])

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
      <section className="page-card dashboard-card ongoing-requests" aria-labelledby="delivery-route-heading">
        <h2 id="delivery-route-heading">Delivery route</h2>
        {summary && <p>{summary}</p>}
        {waypoints.length > 0 && (
          <>
            <h3 className="route-stops-heading">Intermediate points</h3>
            <ol className="route-stops">
              {waypoints.map(({ label, position }, index) => (
                <li key={index}><DetailList items={[
                  ...(label && label !== position ? [{ label: 'Checkpoint', value: label }] : []),
                  { label: 'Address or coordinates', value: position },
                ]} /></li>
              ))}
            </ol>
          </>
        )}
        {pointsError ? (
          <p role="alert">{pointsError}</p>
        ) : !points ? (
          <p role="status">Loading route points…</p>
        ) : !validPoints ? (
          <p role="alert">The route needs a pickup and destination before it can be drawn.</p>
        ) : !locationConfig ? (
          <p>Set the Amazon Location Region and browser API key to display the route.</p>
        ) : routeError ? (
          <p role="alert">{routeError}</p>
        ) : route ? (
          <Suspense fallback={<p role="status">Loading map…</p>}>
            <AwsRouteMap route={route} />
          </Suspense>
        ) : (
          <p role="status">Calculating route…</p>
        )}
      </section>
    </div>
  )
}
