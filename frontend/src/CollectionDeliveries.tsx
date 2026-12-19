import { useEffect, useState } from 'react'
import { calculateDrivingDistance, locationConfig } from './amazonLocation'
import { dashboardRefreshMs, useServerData } from './api'
import type { Supply } from './supplies'

type Facility = { name: string; location: string }
type Delivery = { id: string; shelter: Facility; items: { supply: Supply; quantity: number }[] }
type CollectionQueue = { origin: Facility; current: Delivery | null; upcoming: Delivery[] }

function DeliveryDistance({ origin, destination }: { origin: string; destination: string }) {
  const [distance, setDistance] = useState<number | null>()
  const config = locationConfig

  useEffect(() => {
    if (!config) return
    const controller = new AbortController()
    calculateDrivingDistance(config, origin, destination, controller.signal)
      .then(setDistance)
      .catch(() => {
        if (!controller.signal.aborted) setDistance(null)
      })
    return () => controller.abort()
  }, [config, destination, origin])

  if (!config || distance === null) return <span>Driving distance unavailable</span>
  if (distance === undefined) return <span>Calculating driving distance…</span>
  return <span>{distance.toLocaleString(undefined, { maximumFractionDigits: 1 })} km driving</span>
}

function DeliverySummary({ delivery, origin, horizontal = false }: { delivery: Delivery; origin: string; horizontal?: boolean }) {
  const destination = delivery.shelter.location
  return (
    <article className={horizontal ? 'delivery-card collection-delivery-row' : 'delivery-card'}>
      <div>
        <h3>{delivery.shelter.name}</h3>
        <p>{destination}</p>
      </div>
      <p>Request #{delivery.id.slice(0, 8).toUpperCase()}</p>
      <p><DeliveryDistance key={JSON.stringify([origin, destination])} origin={origin} destination={destination} /></p>
      <ul>
        {delivery.items.map(({ supply, quantity }) => (
          <li key={supply}>{quantity.toLocaleString()} × {supply}</li>
        ))}
      </ul>
    </article>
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
          ? <DeliverySummary key={data.current.id} delivery={data.current} origin={data.origin.location} horizontal />
          : <p>No ongoing delivery.</p>)}
      </section>
      <section className="page-card dashboard-card ongoing-requests">
        <h2>Upcoming delivery requests</h2>
        {data && (data.upcoming.length
          ? <ol className="delivery-list collection-upcoming-list">
              {data.upcoming.map((delivery) => (
                <li key={delivery.id}><DeliverySummary delivery={delivery} origin={data.origin.location} /></li>
              ))}
            </ol>
          : <p>No upcoming delivery requests.</p>)}
      </section>
    </>
  )
}
