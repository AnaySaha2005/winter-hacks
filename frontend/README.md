# HelpingWheel

HelpingWheel helps a shelter request winter supplies and lets a volunteer see where to pick up and deliver them. The React and TypeScript frontend uses Vite. The [FastAPI backend](../backend/README.md) stores accounts and deliveries in [DynamoDB](../database/README.md).

## Frontend

| Page | What it shows | Source |
| --- | --- | --- |
| Home, About, Contact | Public landing and information pages. The Contact page links to the project owner's email. | [App.tsx](src/App.tsx) |
| Sign in and Sign up | Email and password signup and sign-in. Signup also collects the role and phone number. | [App.tsx](src/App.tsx) |
| Volunteer dashboard | Current, upcoming, and completed deliveries. Every delivery opens its details and map. The current delivery can be completed from the dashboard or its detail page. Completing from the detail page returns to the dashboard. Completion also closes the linked shelter request and removes it from the collection queue. | [VolunteerDashboard.tsx](src/VolunteerDashboard.tsx) |
| Delivery request | Pickup details, the destination shelter, the intermediate points supplied with the route, and the route on an Amazon Location map. | [VolunteerDashboard.tsx](src/VolunteerDashboard.tsx), [AwsRouteMap.tsx](src/AwsRouteMap.tsx) |
| Shelter Coordinator dashboard | Submit supplies for automatic collection-store matching, view delivery status and manage saved requests. | [CoordinatorDashboard.tsx](src/CoordinatorDashboard.tsx) |
| Collection Coordinator dashboard | View store inventory and the ongoing and upcoming deliveries with driving distances. | [CollectionDashboard.tsx](src/CollectionDashboard.tsx), [CollectionDeliveries.tsx](src/CollectionDeliveries.tsx) |
| Profile | Volunteers edit personal details. Coordinators edit their shelter's **name**, **location**, contact phone, and description. Collection coordinators edit their store name, location, and coordinator name. The collection ID stays fixed. | [ProfileForm.tsx](src/ProfileForm.tsx) |

## Run locally

Follow the [repository setup](../README.md#run-locally-on-windows) to start DynamoDB and FastAPI. From `frontend`, run `npm install` and `npm start`, then open `http://localhost:5173`.

Vite forwards `/backend/*` to `http://127.0.0.1:3001` during development. Set `MYAPP_BACKEND_URL` in `frontend/.env.local` to use a different HTTPS origin or local HTTP origin. For a hosted frontend with an existing same-origin proxy, set `VITE_BACKEND_ENABLED=true` before building. Local demo accounts are seeded by DynamoDB setup and use the same sign-in API as regular accounts.

## How frontend data flows when a backend is connected

- **Volunteer requests** are always fetched from the backend. [VolunteerDashboard.tsx](src/VolunteerDashboard.tsx) calls `useServerData`, whose [useEffect](src/api.ts) fetches on mount and again 30 seconds after each response while the page stays open.
- **Routes** load from `GET /backend/request_route?id=...`. The response is an ordered array containing the pickup, intermediate points, and destination. [VolunteerDashboard.tsx](src/VolunteerDashboard.tsx) uses the first and last elements as the endpoints and the middle elements as waypoints. [amazonLocation.ts](src/amazonLocation.ts) resolves addresses and asks AWS to calculate the driving geometry. [AwsRouteMap.tsx](src/AwsRouteMap.tsx) displays the result. The route is read-only in the frontend. The backend currently returns only the pickup and destination. Its intermediate-point function is ready for future routing logic.
- **Ongoing shelter requests** are fetched separately on mount and refreshed on the same 30-second schedule. Adding or deleting a request triggers an immediate refresh. When the assigned volunteer completes a delivery, it leaves the active list on the next refresh and remains in saved history. Ongoing counts are requested quantities. The list includes open and assigned requests. The Pending requests section shows newly submitted requests while the worker finds a store. It also shows requests waiting for stock or a driving route. The Retry button becomes available three minutes after submission or the previous retry and rechecks the same request. Matched requests move into the delivery queue and appear on the shelter, collection, and assigned volunteer dashboards on the next refresh.
- **Collection deliveries** refresh every 30 seconds. The oldest queued delivery at a store is ongoing. New matches include the driving distance calculated by the worker. For older deliveries, the frontend calculates the driving distance using Amazon Location. Ongoing and upcoming requests reserve inventory. The available quantity is physical stock minus all reserved units, with a minimum of zero. Canceling releases stock. Volunteer completion deducts physical stock and advances the queue.
- **Profile details** belong in the backend database, keyed to the signed-in account. Volunteer profiles contain the person's name, phone, and description. Shelter profiles contain the facility name, location, phone, and description. The frontend saves profile edits through the relevant PUT endpoint and uses the profile returned by the backend.

## Signed-in profile cache

After the backend confirms sign-in or restores a session, [App.tsx](src/App.tsx) fetches that account's profile. [profileCache.ts](src/profileCache.ts) caches the email, server-returned role, and profile details in the current tab's `sessionStorage` under `myapp.account-profile`. Saving a profile refreshes the cache from the backend response. A page reload can reuse cached details after the backend verifies the same email and role. Logout or an invalid session clears the cache.

The cache does not contain passwords or session tokens. Dashboard permissions use the role in the verified server session, and the backend independently authorizes every protected request. The frontend cannot write to a database until that backend is connected.
## Backend API

The browser sends JSON for writes with a body. Sign-in sets an HTTP-only session cookie, and subsequent same-origin requests use that cookie. The backend must derive the account and role from the session and enforce role and ownership checks on every protected endpoint. Request bodies do not assign roles or ownership. Error responses use `{ error: string }`.

| Method and endpoint | Access | Frontend sends | Backend returns on success | Frontend caller |
| --- | --- | --- | --- | --- |
| `POST /backend/signup` | Public | `{ email: string, password: string, role: Role, phone: string, collectionStore?: { storeName, coordinatorName, location } }` | HTTP 201, `Session` and the session cookie | [App.tsx](src/App.tsx) |
| `POST /backend/signin` | Public | `{ email: string, password: string }` | `Session` and sets the session cookie | [App.tsx](src/App.tsx) |
| `GET /backend/session` | Signed in | Session cookie | `Session` | [App.tsx](src/App.tsx) |
| `POST /backend/logout` | Session if present | No body | `{ ok: true }` and clears the session cookie | [App.tsx](src/App.tsx) |
| `GET /backend/profile` | Volunteer | No body | `VolunteerProfile` | [App.tsx](src/App.tsx), [profileCache.ts](src/profileCache.ts) |
| `PUT /backend/profile` | Volunteer | `VolunteerProfile` | Saved `VolunteerProfile` | [ProfileForm.tsx](src/ProfileForm.tsx), [profileCache.ts](src/profileCache.ts) |
| `GET /backend/shelter_profile` | Coordinator | No body | `ShelterProfile` | [App.tsx](src/App.tsx), [profileCache.ts](src/profileCache.ts) |
| `PUT /backend/shelter_profile` | Coordinator | `ShelterProfile`, with nonempty name and location | Saved `ShelterProfile` | [ProfileForm.tsx](src/ProfileForm.tsx), [profileCache.ts](src/profileCache.ts) |
| `GET /backend/collection_store` | Collection Coordinator | No body | `CollectionProfile` | [profileCache.ts](src/profileCache.ts) |
| `PUT /backend/collection_store` | Collection Coordinator | `CollectionProfile` fields except `collectionId` | Saved `CollectionProfile` | [ProfileForm.tsx](src/ProfileForm.tsx) |
| `GET /backend/collection_stores` | Shelter Coordinator | No body | `{ collectionId: string, storeName: string, location: string }[]` | Store directory API |
| `GET /backend/collection_deliveries` | Owning Collection Coordinator | No body | `{ collectionId: string, origin: Facility, current: CollectionDelivery \| null, upcoming: CollectionDelivery[] }` | [CollectionDeliveries.tsx](src/CollectionDeliveries.tsx) |
| `GET /backend/inventory` | Collection Coordinator | No body | `{ collectionId: string, items: InventoryItem[] }` | [CollectionDashboard.tsx](src/CollectionDashboard.tsx) |
| `PUT /backend/inventory` | Collection Coordinator | `{ supply: string, quantity: number }` with the physical stock quantity | Saved `InventoryItem` | [CollectionDashboard.tsx](src/CollectionDashboard.tsx) |
| `DELETE /backend/inventory?supply=Blankets` | Collection Coordinator | Supply name query parameter | `{ ok: true }` | [CollectionDashboard.tsx](src/CollectionDashboard.tsx) |
| `GET /backend/volunteer_requests` | Volunteer | No body | `{ current: CurrentDelivery \| null, upcoming: Delivery[], completed: Delivery[] }` | [VolunteerDashboard.tsx](src/VolunteerDashboard.tsx) |
| `POST /backend/complete_delivery` | Volunteer assigned to the delivery | `{ id: string }` for the current delivery | Updated delivery lists. The first upcoming delivery becomes current, or current is null if the queue is empty. Linked shelter and collection records are updated in the same transaction. | [VolunteerDashboard.tsx](src/VolunteerDashboard.tsx) |
| `GET /backend/volunteer_request?id=<delivery-id>` | Volunteer | `id` query string | `CurrentDelivery & { status: "current" \| "upcoming" \| "completed" }` | [VolunteerDashboard.tsx](src/VolunteerDashboard.tsx) |
| `GET /backend/request_route?id=<delivery-id>` | Volunteer | `id` query string | Ordered `RoutePoint[]` from pickup to shelter | [VolunteerDashboard.tsx](src/VolunteerDashboard.tsx) |
| `GET /backend/saved_requests` | Coordinator | No body | `SupplyRequest[]` belonging to this account | [CoordinatorDashboard.tsx](src/CoordinatorDashboard.tsx) |
| `GET /backend/ongoing_requests` | Coordinator | No body | `{ shelter: { shelterName: string, location: string } \| null, requests: { id: string, itemCount: string, deliveryStatus: "ongoing" \| "upcoming" \| null, collectionStore?: string }[] }` | [CoordinatorDashboard.tsx](src/CoordinatorDashboard.tsx) |
| `POST /backend/add_request` | Coordinator | `{ items: RequestItem[] }` with positive whole quantities | HTTP 202, pending `SupplyRequest` | [CoordinatorDashboard.tsx](src/CoordinatorDashboard.tsx) |
| `POST /backend/retry_request` | Owning Shelter Coordinator | `{ id: string }` for a pending request | HTTP 202, requeued `SupplyRequest`; HTTP 429 during the 3-minute cooldown | [CoordinatorDashboard.tsx](src/CoordinatorDashboard.tsx) |
| `DELETE /backend/remove_request?id=<request-id>` | Owning coordinator | Request ID query parameter | `{ ok: true }` | [CoordinatorDashboard.tsx](src/CoordinatorDashboard.tsx) |

```ts
type Role = 'volunteer' | 'shelter-coordinator' | 'collection-coordinator'
type Session = { email: string; role: Role }
type VolunteerProfile = { name: string; phone: string; description: string }
type ShelterProfile = { shelterName: string; location: string; phone: string; description: string }

type Delivery = {
  id: string
  distance: number // Coordinator-entered estimated distance in kilometers
  source: string
  shelter: { name: string; location: string }
}
type CurrentDelivery = Delivery & { pickupAddress: string; items: RequestItem[] }
type RoutePoint = { position: string; label: string } // An address, place name, or latitude and longitude
type Facility = { name: string; location: string }
type CollectionDelivery = { id: string; shelter: Facility; items: RequestItem[]; distanceKm: number | null }
type CollectionProfile = { collectionId: string; storeName: string; coordinatorName: string; location: string; phone: string; description: string }
type InventoryItem = { supply: string; quantity: number; reserved: number; available: number }
type RequestItem = { supply: string; quantity: number }
type SupplyRequest = {
  id: string
  items: RequestItem[]
  status: 'open' | 'pending' | 'assigned' | 'completed'
  pendingReason?: 'queued' | 'insufficient_stock' | 'no_road_route' | 'no_volunteer'
  retryAt?: number // Next allowed retry time, as Unix milliseconds
}
```

`itemCount` is a decimal string so that totals remain exact even across several large quantities. The route endpoint returns the points in travel order. For now the array always contains the pickup address and the shelter address.

## Enable the Amazon Location map

Create an [Amazon Location API key](https://docs.aws.amazon.com/location/latest/developerguide/using-apikeys.html) with access to Maps, Places Geocode, and Routes CalculateRoutes. Restrict it to the frontend's allowed website origins. Set these values in `frontend/.env.local` and restart Vite.

```dotenv
VITE_AWS_LOCATION_REGION=us-east-1
VITE_AWS_LOCATION_API_KEY=your_amazon_location_api_key
```

The frontend sends addresses and route coordinates to Amazon Location using this public browser key. It uses the two points returned by FastAPI in development and connected builds. The key is omitted from production builds with no backend configured. The AWS response provides route geometry for MapLibre. Do not put AWS IAM access keys in frontend environment variables.

## Verify

Run `npm run build` in `frontend` to check types and build the app.
