# HelpingWheel frontend

React, TypeScript, and Vite power the browser app. The [FastAPI backend](../backend/README.md) serves API responses under `/backend`.

| Area | How it works | Source |
| --- | --- | --- |
| Home and navigation | Responsive menu, blue truck branding, and a looping 3D truck scene with pause and reduced-motion support. A still image is available when WebGL can't render the scene. | [App.tsx](src/App.tsx), [DeliveryScene.tsx](src/DeliveryScene.tsx), [deliveryAnimation.ts](src/deliveryAnimation.ts) |
| About and Contact | Project overview and a contact link that opens the visitor's mail app. | [App.tsx](src/App.tsx) |
| Sign in, sign up, and profile | Email and password sign-in, signup for all three roles, and role-specific details. | [App.tsx](src/App.tsx), [ProfileForm.tsx](src/ProfileForm.tsx), [profileCache.ts](src/profileCache.ts) |
| Shelter Coordinator | Submit items, follow active deliveries, retry pending requests after three minutes, and see completed requests in saved history. | [CoordinatorDashboard.tsx](src/CoordinatorDashboard.tsx) |
| Collection Coordinator | View current and upcoming deliveries, driving distances, and available, reserved, and physical stock. | [CollectionDashboard.tsx](src/CollectionDashboard.tsx), [CollectionDeliveries.tsx](src/CollectionDeliveries.tsx) |
| Volunteer | See current, upcoming, and completed deliveries. Open any delivery for pickup details and a map. Only the current delivery can be marked completed. | [VolunteerDashboard.tsx](src/VolunteerDashboard.tsx), [AwsRouteMap.tsx](src/AwsRouteMap.tsx) |

## Run locally

Start FastAPI using the [repository setup](../README.md#run-locally-on-windows). Then run the frontend.

```powershell
Set-Location frontend
npm ci
npm start
```

Open [http://localhost:5173](http://localhost:5173). Vite proxies `/backend/*` to `http://127.0.0.1:3001`. The [example configuration](.env.example) lists the optional `MYAPP_BACKEND_URL` override for another backend origin.

## Dashboard data

[api.ts](src/api.ts) fetches dashboard data on mount and polls again 30 seconds after a response. Submitting, retrying, or deleting a shelter request triggers an immediate refresh on that dashboard. Volunteer completion is reflected in the other dashboards on their next refresh. The shelter's active list clears the completed request and its saved history keeps the completed record.

When the worker assigns the request, the collection site and volunteer see the job in their respective queues. In a store, the earliest active entry is ongoing. For a volunteer, the first pending delivery is current. Pending shelter requests show whether they are matching or waiting for stock, a route, or a volunteer.

After a session is verified, [profileCache.ts](src/profileCache.ts) stores the account email, role, and profile in this tab's `sessionStorage` under `myapp.account-profile`. The server session determines access. Logout and session expiry clear the cache.

## Backend API

Requests with bodies send JSON. Sign-in and signup return a session and set an HTTP-only cookie. Same-origin requests send that cookie. Errors return `{ error: string }`. Role and ownership checks run in FastAPI.

| Method and path | Access | Input | Successful response | Frontend caller | Backend handler |
| --- | --- | --- | --- | --- | --- |
| `GET /backend/health` | Public | | `{ ok: true }` | Health probe | [main.py](../backend/main.py) |
| `POST /backend/signup` | Public | Email, password, role, phone, and `collectionStore` details for the collection role | HTTP 201 and `Session` | [App.tsx](src/App.tsx) | [auth.py](../backend/auth.py) |
| `POST /backend/signin` | Public | `{ email, password }` | `Session` | [App.tsx](src/App.tsx) | [auth.py](../backend/auth.py) |
| `GET /backend/session` | Signed in | Session cookie | `Session` | [App.tsx](src/App.tsx) | [auth.py](../backend/auth.py) |
| `POST /backend/logout` | Session if present | | `{ ok: true }` and clears the cookie | [App.tsx](src/App.tsx) | [auth.py](../backend/auth.py) |
| `GET /backend/profile` | Volunteer | | `VolunteerProfile` | [profileCache.ts](src/profileCache.ts) | [dashboard.py](../backend/dashboard.py) |
| `PUT /backend/profile` | Volunteer | `VolunteerProfile` | Saved `VolunteerProfile` | [ProfileForm.tsx](src/ProfileForm.tsx) | [dashboard.py](../backend/dashboard.py) |
| `GET /backend/shelter_profile` | Shelter Coordinator | | `ShelterProfile` | [profileCache.ts](src/profileCache.ts) | [dashboard.py](../backend/dashboard.py) |
| `PUT /backend/shelter_profile` | Shelter Coordinator | `ShelterProfile` with a name and address | Saved `ShelterProfile` | [ProfileForm.tsx](src/ProfileForm.tsx) | [dashboard.py](../backend/dashboard.py) |
| `GET /backend/collection_store` | Collection Coordinator | | `CollectionProfile` | [profileCache.ts](src/profileCache.ts) | [collection.py](../backend/collection.py) |
| `PUT /backend/collection_store` | Collection Coordinator | `CollectionProfile` fields except `collectionId` | Saved `CollectionProfile` | [ProfileForm.tsx](src/ProfileForm.tsx) | [collection.py](../backend/collection.py) |
| `GET /backend/collection_stores` | Shelter Coordinator | | Directory of `{ collectionId, storeName, location }` | Directory API | [collection.py](../backend/collection.py) |
| `GET /backend/collection_deliveries` | Collection Coordinator | | `{ collectionId, origin: Facility, current: CollectionDelivery \| null, upcoming: CollectionDelivery[] }` | [CollectionDeliveries.tsx](src/CollectionDeliveries.tsx) | [collection.py](../backend/collection.py) |
| `GET /backend/inventory` | Collection Coordinator | | `{ collectionId, items: InventoryItem[] }` | [CollectionDashboard.tsx](src/CollectionDashboard.tsx) | [collection.py](../backend/collection.py) |
| `PUT /backend/inventory` | Collection Coordinator | `{ supply, quantity }` with the physical stock count | Saved `InventoryItem` | [CollectionDashboard.tsx](src/CollectionDashboard.tsx) | [collection.py](../backend/collection.py) |
| `DELETE /backend/inventory?supply=<supply>` | Collection Coordinator | Supply name | `{ ok: true }` | [CollectionDashboard.tsx](src/CollectionDashboard.tsx) | [collection.py](../backend/collection.py) |
| `GET /backend/volunteer_requests` | Volunteer | | `{ current: Delivery \| null, upcoming: Delivery[], completed: Delivery[] }` | [VolunteerDashboard.tsx](src/VolunteerDashboard.tsx) | [dashboard.py](../backend/dashboard.py) |
| `GET /backend/volunteer_request?id=<id>` | Assigned volunteer | Delivery ID | `Delivery` with `status` of `current`, `upcoming`, or `completed` | [VolunteerDashboard.tsx](src/VolunteerDashboard.tsx) | [dashboard.py](../backend/dashboard.py) |
| `GET /backend/request_route?id=<id>` | Assigned volunteer | Delivery ID | Ordered `RoutePoint[]` | [VolunteerDashboard.tsx](src/VolunteerDashboard.tsx) | [dashboard.py](../backend/dashboard.py) |
| `POST /backend/complete_delivery` | Assigned volunteer | `{ id }` for the current delivery | Updated volunteer delivery lists | [VolunteerDashboard.tsx](src/VolunteerDashboard.tsx) | [dashboard.py](../backend/dashboard.py) |
| `GET /backend/saved_requests` | Shelter Coordinator | | Own `SupplyRequest[]` | [CoordinatorDashboard.tsx](src/CoordinatorDashboard.tsx) | [dashboard.py](../backend/dashboard.py) |
| `GET /backend/ongoing_requests` | Shelter Coordinator | | `{ shelter, requests: ActiveRequest[] }` | [CoordinatorDashboard.tsx](src/CoordinatorDashboard.tsx) | [dashboard.py](../backend/dashboard.py) |
| `POST /backend/add_request` | Shelter Coordinator | `{ items: RequestItem[] }` with positive whole quantities | HTTP 202 and a pending `SupplyRequest` | [CoordinatorDashboard.tsx](src/CoordinatorDashboard.tsx) | [dashboard.py](../backend/dashboard.py) |
| `POST /backend/retry_request` | Owning Shelter Coordinator | `{ id }` for a pending request | HTTP 202 and a requeued `SupplyRequest`. HTTP 429 during cooldown. | [CoordinatorDashboard.tsx](src/CoordinatorDashboard.tsx) | [dashboard.py](../backend/dashboard.py) |
| `DELETE /backend/remove_request?id=<id>` | Owning Shelter Coordinator | Request ID | `{ ok: true }` | [CoordinatorDashboard.tsx](src/CoordinatorDashboard.tsx) | [dashboard.py](../backend/dashboard.py) |

```ts
type Role = 'volunteer' | 'shelter-coordinator' | 'collection-coordinator'
type Session = { email: string; role: Role }
type VolunteerProfile = { name: string; phone: string; description: string }
type ShelterProfile = { shelterName: string; location: string; phone: string; description: string }
type CollectionProfile = {
  collectionId: string; storeName: string; coordinatorName: string; location: string
  phone: string; description: string
}

type Facility = { name: string; location: string }
type RequestItem = { supply: string; quantity: number }
type InventoryItem = { supply: string; quantity: number; reserved: number; available: number }
type CollectionDelivery = { id: string; shelter: Facility; items: RequestItem[]; distanceKm: number | null }
type Delivery = {
  id: string; source: string; pickupAddress: string; shelter: Facility
  distance: number; items: RequestItem[]
}
type SupplyRequest = {
  id: string; items: RequestItem[]; status: 'open' | 'pending' | 'assigned' | 'completed'
  pendingReason?: 'queued' | 'insufficient_stock' | 'no_road_route' | 'no_volunteer'
  retryAt?: number
}
type ActiveRequest = {
  id: string; itemCount: string; deliveryStatus: 'ongoing' | 'upcoming' | null
  collectionStore?: string
}
type RoutePoint = { position: string; label: string }
```

`distance` and `distanceKm` are in kilometers. `retryAt` uses Unix milliseconds. `itemCount` is a decimal string so large totals stay exact. The `shelter` in the ongoing response contains `shelterName` and `location` when a profile is set, otherwise it is `null`.

## Enable the Amazon Location map

Create an [Amazon Location browser API key](https://docs.aws.amazon.com/location/latest/developerguide/using-apikeys.html) restricted to the website origins that need it, with map rendering, geocoding, and route calculation permissions. Set these values in `frontend/.env.local`, then restart Vite.

```dotenv
VITE_AWS_LOCATION_REGION=us-east-1
VITE_AWS_LOCATION_API_KEY=your_amazon_location_api_key
```

The browser uses the first and last ordered `RoutePoint` entries as pickup and destination and passes any points between them as waypoints. The backend currently supplies pickup and destination. [amazonLocation.ts](src/amazonLocation.ts) geocodes addresses and calculates road geometry. [AwsRouteMap.tsx](src/AwsRouteMap.tsx) renders it with MapLibre. Keep AWS IAM credentials out of frontend environment variables.

## Deployment

Build the static site with `VITE_BACKEND_ENABLED=true` when the public HTTPS origin also serves `/backend/*`.

```powershell
$env:VITE_BACKEND_ENABLED = 'true'
npm run build
```

Upload `dist/` to the static host. With private S3 and CloudFront, send the default behavior to S3 and `/backend/*` to the FastAPI load balancer. Keep API caching disabled and forward the methods, query strings, session cookies, and request headers the API uses, including `Origin`. Configure the React route fallback to serve `index.html` for browser page routes while allowing API responses to pass through. Set FastAPI's `FRONTEND_ORIGINS` to the public site origin.

Run `npm run build` after changes to check TypeScript and produce a new deployable bundle.
