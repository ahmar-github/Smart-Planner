from fastapi import FastAPI
from app.routes.endpoints import router as scheduler_router
from app.routes.csv_upload import router as csv_router

app = FastAPI(title="SmartPlanner API")

app.include_router(scheduler_router)
app.include_router(csv_router)
