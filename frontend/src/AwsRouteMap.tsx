import { useEffect, useRef, useState } from 'react'
import type { Map as MapLibreMap } from 'maplibre-gl'
import 'maplibre-gl/dist/maplibre-gl.css'
import { locationConfig, mapStyleUrl, type DeliveryRoute } from './amazonLocation'

export default function AwsRouteMap({ route }: { route: DeliveryRoute }) {
  const container = useRef<HTMLDivElement>(null)
  const [mapError, setMapError] = useState('')

  useEffect(() => {
    const element = container.current
    if (!element || !locationConfig) return
    const style = mapStyleUrl(locationConfig)
    let active = true
    let map: MapLibreMap | undefined

    async function mountMap() {
      const { Map, Marker, NavigationControl, LngLatBounds } = await import('maplibre-gl')
      if (!active || !element) return

      const view = new Map({
        container: element,
        style,
        center: route.points[0].coordinates,
        zoom: 12,
        scrollZoom: false,
      })
      map = view
      view.addControl(new NavigationControl({ showCompass: false }))
      view.on('error', () => {
        if (active) setMapError('Some map data could not load. Check the Amazon Location map permissions and your connection.')
      })
      view.once('load', () => {
        view.addSource('delivery-route', {
          type: 'geojson',
          data: { type: 'MultiLineString', coordinates: route.lines },
        })
        view.addLayer({
          id: 'delivery-route-line',
          type: 'line',
          source: 'delivery-route',
          layout: { 'line-join': 'round', 'line-cap': 'round' },
          paint: { 'line-color': '#1749d2', 'line-width': 5 },
        })

        const bounds = new LngLatBounds()
        route.lines.forEach((line) => line.forEach((position) => bounds.extend(position)))
        const pickup = route.points[0]
        const destination = route.points[route.points.length - 1]
        for (const [letter, { coordinates, label }] of [['A', pickup], ['B', destination]] as const) {
          bounds.extend(coordinates)
          const marker = document.createElement('div')
          marker.className = 'route-marker'
          marker.textContent = letter
          marker.title = label
          new Marker({ element: marker }).setLngLat(coordinates).addTo(view)
        }
        view.fitBounds(bounds, { padding: 52, maxZoom: 16, duration: 0 })
      })
    }

    void mountMap().catch(() => {
      if (active) setMapError('The interactive map could not load. Check that your browser supports WebGL.')
    })
    return () => {
      active = false
      map?.remove()
    }
  }, [route])

  return (
    <>
      <div className="delivery-map" ref={container} role="region" aria-label="Amazon Location map of the driving route" />
      {mapError && <p role="alert">{mapError}</p>}
    </>
  )
}
