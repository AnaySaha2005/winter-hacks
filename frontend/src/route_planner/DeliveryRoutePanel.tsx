import { lazy, Suspense, useEffect, useState } from 'react'
import { calculateDeliveryRoute, locationConfig, type DeliveryRoute } from '../amazonLocation'
import { api } from '../api'
import DetailList from '../DetailList'

const AwsRouteMap = lazy(() => import('../AwsRouteMap'))

type RouteSummary = {
  mode: string
  distance_m: number
  score: number
  peak_air: number | null
}

export type RoutePoint = { position: string; label: string }

export default function DeliveryRoutePanel({ requestId, points, pointsError }: {
  requestId: string
  points: RoutePoint[] | null
  pointsError?: string
}) {
  const [route, setRoute] = useState<DeliveryRoute | null>(null)
  const [summary, setSummary] = useState<RouteSummary | null>(null)
  const [routeError, setRouteError] = useState('')
  const validPoints = Array.isArray(points) && points.length >= 2 && points.every((point) =>
    point && typeof point.position === 'string' && Boolean(point.position.trim()) && typeof point.label === 'string',
  )

  useEffect(() => {
    if (!points || !validPoints) return
    const origin = points[0].position
    const destination = points[points.length - 1].position
    const controller = new AbortController()
    setRoute(null)
    setRouteError('')
    setSummary(null)
    api<(RouteSummary & { route: DeliveryRoute }) | { mode: 'aws_distance' }>(
      '/route_plan?' + new URLSearchParams({id:requestId}), {signal:controller.signal}
    ).then(async plan => {
      if (controller.signal.aborted) return
      if (plan.mode === 'aws_distance') {
        if (!locationConfig) return
        const standard = await calculateDeliveryRoute(locationConfig, origin, destination,
          points.slice(1,-1).map(p => p.position), controller.signal)
        if (!controller.signal.aborted) setRoute(standard)
        return
      }
      if ('route' in plan) {
        setRoute(plan.route)
        setSummary(plan)
      }
    }).catch((error: unknown) => {
      if (!controller.signal.aborted) {
        setRouteError(error instanceof Error ? error.message : 'Unable to load the delivery route.')
      }
    })
    return () => controller.abort()
  }, [points, validPoints, requestId])

  return (
    <section className="page-card dashboard-card ongoing-requests" aria-labelledby="delivery-route-heading">
      <h2 id="delivery-route-heading">Delivery route</h2>
      {summary && (
        <div className="route-summary">
          <DetailList wide items={[
            { label: 'Best path distance', value: (summary.distance_m / 1000).toFixed(2) + ' km' },
            {
              label: summary.mode === 'cpcb_subindex' ? 'Peak pollutant sub-index (CPCB)' : 'Estimated peak CPCB AQI',
              value: (summary.mode === 'cpcb_aqi' || summary.mode === 'cpcb_subindex') && summary.peak_air !== null
                ? summary.peak_air.toFixed(0)
                : 'Unavailable',
            },
            {
              label: summary.mode === 'cpcb_aqi' || summary.mode === 'cpcb_subindex' ? 'AQI-weighted route score' : 'Route score',
              value: summary.score.toFixed(3),
            },
          ]} />
          <p className="route-attribution">
            <span>Road data:</span> © OpenStreetMap contributors
            {(summary.mode === 'cpcb_aqi' || summary.mode === 'cpcb_subindex') && (
              <> · <span>Air quality data:</span> <a href="https://openaq.org/">OpenAQ</a></>
            )}
          </p>
        </div>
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
  )
}
