export const supplies = [
  'Blankets',
  'Winter jackets',
  'Sweaters',
  'Thermal clothing',
  'Winter socks',
  'Gloves',
  'Warm hats',
  'Scarves',
  'Winter boots',
  'Sleeping bags',
] as const

export type Supply = (typeof supplies)[number]
