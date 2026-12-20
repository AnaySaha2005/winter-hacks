export const requestPathPrefix = '/dashboard/requests/'

export function deliveryPath(id: string) {
  return requestPathPrefix + encodeURIComponent(id)
}
