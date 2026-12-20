import { useServerData, type ProfileType } from './api'
import DetailList from './DetailList'
import { CompleteDeliveryButton, DeliveryStops, type CurrentDelivery } from './VolunteerDashboard'
import DeliveryRoutePanel from './route_planner/DeliveryRoutePanel'

type DeliveryDetails = CurrentDelivery & { status: 'current' | 'upcoming' | 'completed' }

export default function DeliveryRequestPage({ requestId, role, onCompleted }: { requestId: string; role: ProfileType; onCompleted: () => void }) {
  const query = '?' + new URLSearchParams({ id: requestId })
  const { data: delivery, error } = useServerData<DeliveryDetails>('/delivery_details' + query)

  if (error) return <div className="dashboard"><h1>Delivery request</h1><p role="alert">{error}</p></div>
  if (!delivery) return <div className="dashboard"><h1>Delivery request</h1><p role="status">Loading delivery…</p></div>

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
        {role === 'volunteer' && delivery.status === 'current' && (
          <CompleteDeliveryButton id={delivery.id} onCompleted={onCompleted} />
        )}
      </section>
      <DeliveryRoutePanel requestId={requestId} />
    </div>
  )
}
