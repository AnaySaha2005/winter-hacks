import { useState } from 'react'

// C02 → S03 and C02 → S01 from route_planner/data/{routes,checkpoints}.csv.
// The mean is distance-weighted over road segments, not an average of these points.
const trips = [
  { to: 'Ballygunge Place', metres: 3746.57, shortest: 3133.37, mean: 79.3, directMean: 91.03,
    air: [79.69, 67.11, 58.5, 126.49, 107.39] },
  { to: 'Sarat Ghosh Garden Road', metres: 9813.92, shortest: 8468.84, mean: 104.57, directMean: 140.91,
    air: [79.69, 67.11, 64.44, 71.98, 152.75, 86.64, 91.48, 95.16, 177.64, 156.96, 120.2] },
]

export default function RouteDemo() {
  const [index, setIndex] = useState(0)
  const [point, setPoint] = useState(0)
  const trip = trips[index]
  const last = trip.air.length - 1
  const location = point === 0 ? 'Pickup' : point === last ? 'Shelter' : point + ' km'
  return (
    <section id="route-demo" className="route-demo" aria-labelledby="demo-title">
      <div className="demo-intro">
        <span className="kicker">Kolkata · Simulated AQI</span>
        <h2 id="demo-title">Is the detour worth it?</h2>
        <p>From Lee Road, the longer route adds {Math.round(trip.metres - trip.shortest).toLocaleString('en-IN')} m and lowers the estimated average AQI from {Math.round(trip.directMean)} to {Math.round(trip.mean)}.</p>
        <label>Destination
          <select value={index} onChange={event => { setIndex(Number(event.target.value)); setPoint(0) }}>
            {trips.map((t, i) => <option key={t.to} value={i}>{t.to}</option>)}
          </select>
        </label>
      </div>
      <div className="trip-panel">
        <div className="trip-head"><strong>Air along the route</strong><span>{(trip.metres / 1000).toFixed(2)} km</span></div>
        <div className="readings" role="group" aria-label="Select a checkpoint">
          {trip.air.map((air, i) => (
            <button key={i} type="button" aria-pressed={i === point} onClick={() => setPoint(i)}
              aria-label={(i === 0 ? 'Pickup' : i === last ? 'Shelter' : i + ' km') + ', simulated AQI ' + Math.round(air)}>
              <span style={{ height: air / 2 + '%' }} />
            </button>
          ))}
        </div>
        <div className="trip-ends"><span>Pickup</span><span>Shelter</span></div>
        <output aria-live="polite">{location} · AQI {Math.round(trip.air[point])}</output>
        <small>Select a bar to inspect a checkpoint. Lower AQI means cleaner air.</small>
      </div>
    </section>
  )
}
