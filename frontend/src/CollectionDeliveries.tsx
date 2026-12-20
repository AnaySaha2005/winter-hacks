import { dashboardRefreshMs, useServerData } from './api'
import type { Supply } from './supplies'
import DetailList from './DetailList'
import { deliveryPath } from './route_planner/deliveryPath'

type Facility = { name: string; location: string }
type Delivery = { id: string; shelter: Facility; distanceKm?: number | null; items: { supply: Supply; quantity: number }[] }
type CollectionQueue = { origin: Facility; current: Delivery | null; upcoming: Delivery[] }

function formattedDistance(distance: number) {
  return distance.toLocaleString(undefined, { maximumFractionDigits: 1 }) + ' km driving'
}

function DeliverySummary({ delivery, origin, horizontal = false }: { delivery: Delivery; origin: Facility; horizontal?: boolean }) {
  const destination = delivery.shelter.location
  const distance = delivery.distanceKm == null ? 'See saved route' : formattedDistance(delivery.distanceKm)

  return (
    <a className="delivery-card collection-delivery-card delivery-request-link" href={deliveryPath(delivery.id)}>
      <div className="delivery-card-header">
        <h3>Request ID: #{delivery.id.slice(0, 8).toUpperCase()}</h3>
        <span>View delivery map <span aria-hidden="true">→</span></span>
      </div>
      <DetailList wide={horizontal} items={[
        { label: 'Collection site', value: origin.name },
        { label: 'Pickup address', value: origin.location },
        { label: 'Shelter', value: delivery.shelter.name },
        { label: 'Shelter address', value: destination },
        { label: 'Driving distance', value: distance },
      ]} />
      <div className="supply-details">
        <h4>Requested supplies</h4>
        <DetailList wide={horizontal} items={delivery.items.map(({ supply, quantity }) => ({
          label: supply, value: quantity.toLocaleString(),
        }))} />
      </div>
    </a>
  )
}

export default function CollectionDeliveries() {
  const { data, error } = useServerData<CollectionQueue>('/collection_deliveries', dashboardRefreshMs)

  return (
    <>
      <section className="page-card dashboard-card ongoing-requests">
        <h2>Ongoing delivery</h2>
        {error && <p role="alert">{error}</p>}
        {!error && !data && <p role="status">Loading delivery requests…</p>}
        {data && (data.current
          ? <DeliverySummary key={data.current.id} delivery={data.current} origin={data.origin} horizontal />
          : <p>No ongoing delivery.</p>)}
      </section>
      <section className="page-card dashboard-card ongoing-requests">
        <h2>Upcoming delivery requests</h2>
        {data && (data.upcoming.length
          ? <ol className="delivery-list collection-upcoming-list">
              {data.upcoming.map((delivery) => (
                <li key={delivery.id}><DeliverySummary delivery={delivery} origin={data.origin} /></li>
              ))}
            </ol>
          : <p>No upcoming delivery requests.</p>)}
      </section>
    </>
  )
}
