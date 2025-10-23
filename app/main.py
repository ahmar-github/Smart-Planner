from fastapi import FastAPI
from app.routes.endpoints import router as scheduler_router

app = FastAPI(title="CP-SAT Scheduler API")
app.include_router(scheduler_router)
