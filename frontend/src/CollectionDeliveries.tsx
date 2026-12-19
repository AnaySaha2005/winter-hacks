import { useEffect, useState } from 'react'
import { calculateDrivingDistance, locationConfig } from './amazonLocation'
import { dashboardRefreshMs, useServerData } from './api'
import type { Supply } from './supplies'
import DetailList from './DetailList'

type Facility = { name: string; location: string }
type Delivery = { id: string; shelter: Facility; distanceKm?: number | null; items: { supply: Supply; quantity: number }[] }
type CollectionQueue = { origin: Facility; current: Delivery | null; upcoming: Delivery[] }

function formattedDistance(distance: number) {
  return distance.toLocaleString(undefined, { maximumFractionDigits: 1 }) + ' km driving'
}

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
  return <span>{formattedDistance(distance)}</span>
}

function DeliverySummary({ delivery, origin, horizontal = false }: { delivery: Delivery; origin: Facility; horizontal?: boolean }) {
  const destination = delivery.shelter.location
  const distance = delivery.distanceKm == null
    ? <DeliveryDistance key={JSON.stringify([origin.location, destination])} origin={origin.location} destination={destination} />
    : formattedDistance(delivery.distanceKm)

  return (
    <article className="delivery-card collection-delivery-card">
      <h3>Request ID: #{delivery.id.slice(0, 8).toUpperCase()}</h3>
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
