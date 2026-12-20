import { lazy, Suspense } from 'react'
import { locationConfig, type DeliveryRoute } from '../amazonLocation'
import { useServerData } from '../api'
import DetailList from '../DetailList'

const AwsRouteMap = lazy(() => import('../AwsRouteMap'))

type SavedRoute = {
  mode: string
  distance_m: number
  score: number
  peak_air: number | null
  route: DeliveryRoute
}

export default function DeliveryRoutePanel({ requestId }: { requestId: string }) {
  const { data: summary, error } = useServerData<SavedRoute>(
    '/route_plan?' + new URLSearchParams({ id: requestId }),
  )

  return (
    <section className="page-card dashboard-card ongoing-requests" aria-labelledby="delivery-route-heading">
      <h2 id="delivery-route-heading">Delivery route</h2>
      {summary && (
        <div className="route-summary">
          <DetailList wide items={[
            { label: 'Saved route distance', value: (summary.distance_m / 1000).toFixed(2) + ' km' },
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
            <span>Road data:</span> {summary.mode === 'aws_distance' ? 'Amazon Location' : '© OpenStreetMap contributors'}
            {(summary.mode === 'cpcb_aqi' || summary.mode === 'cpcb_subindex') && (
              <> · <span>Air quality data:</span> <a href="https://openaq.org/">OpenAQ</a></>
            )}
          </p>
        </div>
      )}
      {error ? (
        <p role="alert">{error}</p>
      ) : !summary ? (
        <p role="status">Loading delivery route…</p>
      ) : !locationConfig ? (
        <p>Set the Amazon Location Region and browser API key to display the route.</p>
      ) : (
        <Suspense fallback={<p role="status">Loading map…</p>}>
          <AwsRouteMap route={summary.route} />
        </Suspense>
      )}
    </section>
  )
}
