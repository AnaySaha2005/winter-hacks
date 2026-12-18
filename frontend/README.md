# myapp

myapp helps a shelter request winter supplies and lets a volunteer see where to pick up and deliver them. The React and TypeScript frontend uses Vite. This repository contains the frontend and the API contract for a future backend.

## Frontend

| Page | What it shows | Source |
| --- | --- | --- |
| Home, About, Contact | Public landing and information pages. The Contact form has no delivery service yet. | [App.tsx](src/App.tsx) |
| Sign in and Sign up | Email and password sign-in is available when a backend is configured. | [App.tsx](src/App.tsx) |
| Volunteer dashboard | Current, upcoming, and completed deliveries. Every delivery opens its details and map. The current delivery can be completed from the dashboard or its detail page. Completing from the detail page returns to the dashboard. | [VolunteerDashboard.tsx](src/VolunteerDashboard.tsx) |
| Delivery request | Pickup details, the destination shelter, the intermediate points supplied with the route, and the route on an Amazon Location map. | [VolunteerDashboard.tsx](src/VolunteerDashboard.tsx), [AwsRouteMap.tsx](src/AwsRouteMap.tsx) |
| Shelter Coordinator dashboard | Select winter supplies and quantities, review ongoing and saved requests, or remove a saved request. | [CoordinatorDashboard.tsx](src/CoordinatorDashboard.tsx) |
| Profile | Volunteers edit personal details. Coordinators edit their shelter's **name**, **location**, contact phone, and description. A shelter is a facility with its own record. | [ProfileForm.tsx](src/ProfileForm.tsx) |

## Run locally

Use Node.js 22.11 or newer. Run `npm install` and `npm start` in `frontend`. Open `http://localhost:5173`. The public pages work without a backend. Production sign-in, profiles, and live dashboard data need a backend connection.

When a backend is available for development, set `MYAPP_BACKEND_URL` in `frontend/.env.local` and restart Vite. Use an HTTPS origin or local HTTP on localhost. [Vite](vite.config.ts) will forward `/backend/*` to that service, preserving the endpoint paths. For a hosted frontend with an existing same-origin proxy, set `VITE_BACKEND_ENABLED=true` before building instead.

## Local test accounts

Run `npm start` and open `http://localhost:5173/signup` without a backend configured.

- Enter `volunteer@gmail.com` for the Volunteer dashboard and personal profile.
- Enter `shelter@gmail.com` for the Shelter Coordinator dashboard and facility profile.

The shorthand `volunteer.gmail.com` and `shelter.gmail.com` also works. No password or `/backend` request is needed. A configured Amazon Location key can still load the volunteer route map directly from AWS. Changes stay in the current browser tab, including deliveries marked completed. The local adapter is excluded from production builds and disabled when a backend is configured. All real `/backend/*` paths remain unchanged.
## How frontend data flows when a backend is connected

- **Volunteer requests** are always fetched from the backend. [VolunteerDashboard.tsx](src/VolunteerDashboard.tsx) calls `useServerData`, whose [useEffect](src/api.ts) fetches on mount and again 30 seconds after each response while the page stays open.
- **Routes** load from `GET /backend/request_route?id=...`. The response is an ordered array containing the pickup, intermediate points, and destination. [VolunteerDashboard.tsx](src/VolunteerDashboard.tsx) uses the first and last elements as the endpoints and the middle elements as waypoints. [amazonLocation.ts](src/amazonLocation.ts) resolves addresses and asks AWS to calculate the driving geometry. [AwsRouteMap.tsx](src/AwsRouteMap.tsx) displays the result. The route is read-only in the frontend. The backend controls which intermediate points are shown and in what order.
- **Ongoing shelter requests** are fetched separately on mount and refreshed on the same 30-second schedule. Adding or deleting a request triggers an immediate refresh. Ongoing counts are requested quantities. This prototype counts all open saved requests and has no live fulfillment status.
- **Profile details** belong in the backend database, keyed to the signed-in account. Volunteer profiles contain the person's name, phone, and description. Shelter profiles contain the facility name, location, phone, and description. The frontend saves profile edits through the relevant PUT endpoint and uses the profile returned by the backend.

## Signed-in profile cache

After the backend confirms sign-in or restores a session, [App.tsx](src/App.tsx) fetches that account's profile. [profileCache.ts](src/profileCache.ts) caches the email, server-returned role, and profile details in the current tab's `sessionStorage` under `myapp.account-profile`. Saving a profile refreshes the cache from the backend response. A page reload can reuse cached details after the backend verifies the same email and role. Logout or an invalid session clears the cache.

The cache does not contain passwords or session tokens. Dashboard permissions use the role in the verified server session, and a future backend must independently authorize every protected request. The frontend cannot write to a database until that backend is connected.
## Expected backend API

The browser sends JSON for writes with a body. Sign-in sets an HTTP-only session cookie, and subsequent same-origin requests use that cookie. The backend must derive the account and role from the session and enforce role and ownership checks on every protected endpoint. Request bodies do not assign roles or ownership. Error responses use `{ error: string }`.

| Method and endpoint | Access | Frontend sends | Backend returns on success | Frontend caller |
| --- | --- | --- | --- | --- |
| `POST /backend/signin` | Public | `{ email: string, password: string }` | `Session` and sets the session cookie | [App.tsx](src/App.tsx) |
| `GET /backend/session` | Signed in | Session cookie | `Session` | [App.tsx](src/App.tsx) |
| `POST /backend/logout` | Session if present | No body | `{ ok: true }` and clears the session cookie | [App.tsx](src/App.tsx) |
| `GET /backend/profile` | Volunteer | No body | `VolunteerProfile` | [App.tsx](src/App.tsx), [profileCache.ts](src/profileCache.ts) |
| `PUT /backend/profile` | Volunteer | `VolunteerProfile` | Saved `VolunteerProfile` | [ProfileForm.tsx](src/ProfileForm.tsx), [profileCache.ts](src/profileCache.ts) |
| `GET /backend/shelter_profile` | Coordinator | No body | `ShelterProfile` | [App.tsx](src/App.tsx), [profileCache.ts](src/profileCache.ts) |
| `PUT /backend/shelter_profile` | Coordinator | `ShelterProfile`, with nonempty name and location | Saved `ShelterProfile` | [ProfileForm.tsx](src/ProfileForm.tsx), [profileCache.ts](src/profileCache.ts) |
| `GET /backend/volunteer_requests` | Volunteer | No body | `{ current: CurrentDelivery \| null, upcoming: Delivery[], completed: Delivery[] }` | [VolunteerDashboard.tsx](src/VolunteerDashboard.tsx) |
| `POST /backend/complete_delivery` | Volunteer assigned to the delivery | `{ id: string }` for the current delivery | Updated delivery lists. The first upcoming delivery becomes current, or current is null if the queue is empty. | [VolunteerDashboard.tsx](src/VolunteerDashboard.tsx) |
| `GET /backend/volunteer_request?id=DEL-001` | Volunteer | `id` query string | `CurrentDelivery & { status: "current" \| "upcoming" \| "completed" }` | [VolunteerDashboard.tsx](src/VolunteerDashboard.tsx) |
| `GET /backend/request_route?id=DEL-001` | Volunteer | `id` query string | Ordered `RoutePoint[]` from pickup to shelter | [VolunteerDashboard.tsx](src/VolunteerDashboard.tsx) |
| `GET /backend/saved_requests` | Coordinator | No body | `SupplyRequest[]` belonging to this account | [CoordinatorDashboard.tsx](src/CoordinatorDashboard.tsx) |
| `GET /backend/ongoing_requests` | Coordinator | No body | `{ shelter: { shelterName: string, location: string } \| null, requests: { id: number, itemCount: string }[] }` | [CoordinatorDashboard.tsx](src/CoordinatorDashboard.tsx) |
| `POST /backend/add_request` | Coordinator | `{ items: RequestItem[] }` with positive whole quantities | HTTP 201, created `SupplyRequest` | [CoordinatorDashboard.tsx](src/CoordinatorDashboard.tsx) |
| `DELETE /backend/remove_request?id=123` | Owning coordinator | Positive integer `id` query parameter | `{ ok: true }` | [CoordinatorDashboard.tsx](src/CoordinatorDashboard.tsx) |

```ts
type Session = { email: string; role: 'volunteer' | 'shelter-coordinator' }
type VolunteerProfile = { name: string; phone: string; description: string }
type ShelterProfile = { shelterName: string; location: string; phone: string; description: string }

type Delivery = {
  id: string
  distance: number // Approximate demo driving distance in kilometers
  source: string
  shelter: { name: string; location: string }
}
type CurrentDelivery = Delivery & { pickupAddress: string }
type RoutePoint = { position: string; label: string } // An address, place name, or latitude and longitude
type RequestItem = { supply: string; quantity: number }
type SupplyRequest = { id: number; items: RequestItem[] }
```

`itemCount` is a decimal string so that totals remain exact even across several large quantities. The route endpoint returns the points in travel order. For example, it can return a pickup address, two intermediate coordinate pairs, and the shelter address in a four-element array.

## Enable the Amazon Location map

Create an [Amazon Location API key](https://docs.aws.amazon.com/location/latest/developerguide/using-apikeys.html) with access to Maps, Places Geocode, and Routes CalculateRoutes. Restrict it to the frontend's allowed website origins. Set these values in `frontend/.env.local` and restart Vite.

```dotenv
VITE_AWS_LOCATION_REGION=us-east-1
VITE_AWS_LOCATION_API_KEY=your_amazon_location_api_key
```

The frontend sends addresses and route coordinates to Amazon Location using this public browser key. It works in localhost development with local route data, and in connected builds with backend route data. The key is omitted from production builds with no backend configured. The AWS response provides route geometry for MapLibre. Do not put AWS IAM access keys in frontend environment variables.

## Verify

Run `npm run build` in `frontend` to check types and build the app.
