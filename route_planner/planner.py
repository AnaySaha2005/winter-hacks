"""Local planner. Bind to loopback only. The main app uses session auth."""

import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, APIRouter
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from route_planner.airroute import DATA, best_path, roads

Pin = str | tuple[float, float]


class Trip(BaseModel):
    source: Pin
    destination: Pin
    weight: float = Field(1, ge=0, le=5)


async def tick():
    while True:
        await asyncio.to_thread(lambda: roads().current())
        await asyncio.sleep(30)


@asynccontextmanager
async def lifespan(app):
    task = asyncio.create_task(tick())
    try:
        yield
    finally:
        task.cancel()


app = FastAPI(lifespan=lifespan)
router = APIRouter()


@router.post("/path")
def path(t: Trip):
    try:
        return best_path(t.source, t.destination, t.weight)
    except ValueError as e:
        raise HTTPException(422, str(e))


@app.get("/")
def page():
    return FileResponse(DATA / "planner.html")


app.include_router(router)

from fastapi.staticfiles import StaticFiles
app.mount("/leaflet", StaticFiles(directory=DATA / "leaflet"), name="leaflet")
