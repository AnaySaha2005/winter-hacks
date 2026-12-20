export type Coordinates = [longitude: number, latitude: number]

type LocationServiceConfig = { region: string; apiKey: string }

export type DeliveryRoute = {
  lines: Coordinates[][]
  points: { label: string; coordinates: Coordinates }[]
}

declare const __MYAPP_AWS_LOCATION_CONFIG__: LocationServiceConfig | null
export const locationConfig = __MYAPP_AWS_LOCATION_CONFIG__

export function mapStyleUrl(config: LocationServiceConfig) {
  const url = new URL('/v2/styles/Standard/descriptor', 'https://maps.geo.' + config.region + '.amazonaws.com')
  url.searchParams.set('key', config.apiKey)
  return url.href
}
