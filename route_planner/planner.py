"""Local planner. Bind to loopback only. The main app uses session auth."""

import asyncio, os
from contextlib import asynccontextmanager
from fastapi import FastAPI, HTTPException, APIRouter
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field
from route_planner.airroute import DATA, best_path, compare, roads, update_graph

Pin = str | tuple[float, float]


class Trip(BaseModel):
    source: Pin
    destination: Pin
    weight: float = Field(1, ge=0, le=5)


class Batch(BaseModel):
    sources: list[Pin] = Field(min_length=1, max_length=20)
    destinations: list[Pin] = Field(min_length=1, max_length=20)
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


@router.post("/compare")
def matrix(t: Batch):
    if len(t.sources) * len(t.destinations) > 36:
        raise HTTPException(422, "Split into batches of 36 pairs")
    return compare(t.sources, t.destinations, t.weight)


@app.post("/update")
def update():
    if os.getenv("AIR_MODE", "demo") != "demo":
        raise HTTPException(409, "Live measurements refresh automatically")
    return update_graph()


@app.get("/")
def page():
    return FileResponse(DATA / "planner.html")


app.include_router(router)

from fastapi.staticfiles import StaticFiles
app.mount("/leaflet", StaticFiles(directory=DATA / "leaflet"), name="leaflet")
