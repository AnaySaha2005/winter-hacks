export type Coordinates = [longitude: number, latitude: number]

type LocationServiceConfig = { region: string; apiKey: string }

type GeocodeResponse = { ResultItems?: { Position?: Coordinates }[] }
type DirectionsResponse = {
  Routes?: { Summary?: { Distance?: number }; Legs?: { Geometry?: { LineString?: Coordinates[] } }[] }[]
}

export type DeliveryRoute = {
  lines: Coordinates[][]
  points: { label: string; coordinates: Coordinates }[]
}

declare const __MYAPP_AWS_LOCATION_CONFIG__: LocationServiceConfig | null
export const locationConfig = __MYAPP_AWS_LOCATION_CONFIG__

function serviceUrl(config: LocationServiceConfig, service: 'places' | 'routes' | 'maps', path: string) {
  const url = new URL(path, 'https://' + service + '.geo.' + config.region + '.amazonaws.com')
  url.searchParams.set('key', config.apiKey)
  return url
}

export function mapStyleUrl(config: LocationServiceConfig) {
  return serviceUrl(config, 'maps', '/v2/styles/Standard/descriptor').href
}

async function request<T>(url: URL, body: object, signal: AbortSignal): Promise<T> {
  const response = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
    signal,
  })
  if (response.status === 401 || response.status === 403) {
    throw new Error('Amazon Location denied the request. Check the API key, allowed website, and Region.')
  }
  if (!response.ok) throw new Error('Amazon Location could not calculate this route. Check the stops and try again.')
  return response.json()
}

async function resolvePoint(config: LocationServiceConfig, label: string, signal: AbortSignal, bias?: Coordinates): Promise<Coordinates> {
  const coordinatePair = label.match(/^([+-]?(?:\d+(?:\.\d+)?|\.\d+))\s*,\s*([+-]?(?:\d+(?:\.\d+)?|\.\d+))$/)
  if (coordinatePair) {
    const latitude = Number(coordinatePair[1])
    const longitude = Number(coordinatePair[2])
    if (Math.abs(latitude) > 90 || Math.abs(longitude) > 180) {
      throw new Error('Invalid coordinates: ' + label + '. Enter latitude first, then longitude.')
    }
    return [longitude, latitude]
  }

  const result = await request<GeocodeResponse>(serviceUrl(config, 'places', '/v2/geocode'), {
    QueryText: label,
    MaxResults: 1,
    ...(bias ? { BiasPosition: bias } : {}),
  }, signal)
  const position = result.ResultItems?.[0]?.Position
  if (!position) throw new Error('Could not find ' + label + '. Try a full address or latitude and longitude.')
  return position
}

export async function calculateDrivingDistance(config: LocationServiceConfig, origin: string, destination: string, signal: AbortSignal) {
  const [start, finish] = await Promise.all([
    resolvePoint(config, origin, signal),
    resolvePoint(config, destination, signal),
  ])
  const result = await request<DirectionsResponse>(serviceUrl(config, 'routes', '/v2/routes'), {
    Origin: start,
    Destination: finish,
    TravelMode: 'Car',
    LegAdditionalFeatures: ['Summary'],
  }, signal)
  const meters = result.Routes?.[0]?.Summary?.Distance
  if (typeof meters !== 'number' || !Number.isFinite(meters) || meters < 0) throw new Error('Driving distance is unavailable.')
  return meters / 1000
}

export async function calculateDeliveryRoute(config: LocationServiceConfig, origin: string, destination: string, waypoints: string[], signal: AbortSignal): Promise<DeliveryRoute> {
  const [start, finish] = await Promise.all([
    resolvePoint(config, origin, signal),
    resolvePoint(config, destination, signal),
  ])
  const intermediate = await Promise.all(waypoints.map((label) => resolvePoint(config, label, signal, start)))
  const result = await request<DirectionsResponse>(serviceUrl(config, 'routes', '/v2/routes'), {
    Origin: start,
    Destination: finish,
    TravelMode: 'Car',
    LegGeometryFormat: 'Simple',
    ...(intermediate.length ? {
      Waypoints: intermediate.map((position) => ({ Position: position, PassThrough: true })),
    } : {}),
  }, signal)

  const lines = result.Routes?.[0]?.Legs?.flatMap(({ Geometry }) =>
    Geometry?.LineString && Geometry.LineString.length >= 2 ? [Geometry.LineString] : [],
  ) ?? []
  if (!lines.length) throw new Error('No driving route could be found through those points.')

  return {
    lines,
    points: [
      { label: origin, coordinates: start },
      ...waypoints.map((label, index) => ({ label, coordinates: intermediate[index] })),
      { label: destination, coordinates: finish },
    ],
  }
}
