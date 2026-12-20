# HelpingWheel frontend

The React and TypeScript frontend has responsive dashboards for shelters, collection stores, and volunteers. Linked users open the same saved delivery map. Sign-in errors and action updates appear in dismissible blue toasts.

## Run locally

Start [FastAPI](../README.md#run-locally-on-windows), then run `npm ci` and `npm start` in the frontend folder. Open [localhost:5173](http://localhost:5173). Vite proxies `/backend` to port `3001`.

## Backend API

Paths share the `/backend` prefix. Bodies use JSON. FastAPI sets an HTTP-only session cookie and verifies roles and ownership. See [OpenAPI](http://127.0.0.1:3001/docs) for request and response schemas.

| Endpoints | Data | Frontend and backend |
| --- | --- | --- |
| `POST /signup`, `POST /signin`, `GET /session`, `POST /logout` | Credentials and signup details in, session and role out | [Account pages](src/App.tsx), [Auth](../backend/auth.py) |
| `GET/PUT /profile`, `/shelter_profile`, `/collection_store` | Role-specific contact and location fields | [Profile form](src/ProfileForm.tsx), [Profiles](../backend/dashboard.py), [Stores](../backend/collection.py) |
| `GET /saved_requests`, `GET /ongoing_requests`, `POST /add_request`, `POST /retry_request`, `DELETE /remove_request` | Supply quantities, request IDs, matching and delivery statuses | [Shelter dashboard](src/CoordinatorDashboard.tsx), [Requests](../backend/dashboard.py) |
| `GET/PUT/DELETE /inventory`, `GET /collection_deliveries` | Physical, reserved, and available stock plus store delivery queues | [Collection dashboard](src/CollectionDashboard.tsx), [Collection deliveries](src/CollectionDeliveries.tsx), [Collection API](../backend/collection.py) |
| `GET /volunteer_requests`, `POST /complete_delivery` | Current, upcoming, and completed deliveries. Completion takes a delivery ID. | [Volunteer dashboard](src/VolunteerDashboard.tsx), [Deliveries](../backend/dashboard.py) |
| `GET /delivery_details`, `GET /route_plan` | Linked request or delivery ID in, details and saved road geometry out | [Delivery page](src/DeliveryRequestPage.tsx), [Route panel](src/route_planner/DeliveryRoutePanel.tsx), [Delivery API](../route_planner/delivery.py) |

Dashboards refresh about every 30 seconds. Actions refresh the data on the current dashboard.

## Enable the Amazon Location map

Copy [`.env.example`](.env.example) to `.env.local`. Set `VITE_AWS_LOCATION_REGION` and a browser-restricted `VITE_AWS_LOCATION_API_KEY`. The backend provides the saved path geometry.

## Deployment

Run `npm run build` and serve `dist/`. Set `VITE_BACKEND_ENABLED=true` for a build served behind a same-origin `/backend` proxy.
