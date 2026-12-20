import { useState } from 'react'

import { trips } from './demoData'

// airroute.py uses scale 250 for simulated AQI and a default weight of 1.
function score(route: typeof trips[number]['routes'][number]) {
  return (route.km * (1 + route.mean / 250)).toFixed(5)
}

export default function RouteDemo() {
  const [index, setIndex] = useState(0)
  const [point, setPoint] = useState(0)
  const trip = trips[index]
  const [chosen, shortest] = trip.routes
  const last = trip.air.length - 1
  const location = point === 0 ? 'Pickup' : point === last ? 'Shelter' : point + ' km'
  return (
    <section id="route-demo" className="route-demo" aria-labelledby="demo-title">
      <div className="demo-intro">
        <span className="kicker">Kolkata · Simulated AQI</span>
        <h2 id="demo-title">Is the <em>detour</em> worth it?</h2>
        <p>From Lee Road, an extra {Math.round((chosen.km - shortest.km) * 1000).toLocaleString('en-IN')} m brings peak AQI down from {shortest.peak.toFixed(2)} to {chosen.peak.toFixed(2)}.</p>
        <label>Destination
          <select value={index} onChange={event => { setIndex(Number(event.target.value)); setPoint(0) }}>
            {trips.map((t, i) => <option key={t.to} value={i}>{t.to}</option>)}
          </select>
        </label>
        <table className="scores">
          <thead><tr><th>Route</th><th>km</th><th>Avg AQI</th><th>Score</th></tr></thead>
          <tbody>{trip.routes.map((route, i) =>
            <tr key={i}><th scope="row">{i ? 'Shortest' : 'Lower peak'}</th>
              <td>{route.km.toFixed(2)}</td><td>{route.mean.toFixed(2)}</td><td>{score(route)}</td>
            </tr>)}</tbody>
        </table>
        <details><summary>Why choose a higher score?</summary>
          <p>The planner first finds the lowest possible peak AQI, then the shortest route under that limit. The score also accounts for distance, so a longer route can score higher.</p>
          <p>Demo score = km × (1 + average AQI ÷ 250). The average weights each road segment by its length. Checkpoint bars sample the route at kilometre intervals and at the destination.</p>
        </details>
      </div>
      <div className="trip-panel">
        <div className="trip-head"><strong>Lower-peak route</strong><span>{chosen.km.toFixed(2)} km</span></div>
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
