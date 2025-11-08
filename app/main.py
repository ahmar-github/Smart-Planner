from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse

from app.routes.endpoints import router as scheduler_router
from app.routes.csv_upload import router as csv_router

app = FastAPI(title="SmartPlanner API")

# -----------------------------
# CORS Middleware (for testing)
# -----------------------------
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # or restrict to ["http://127.0.0.1:5500"]
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# -----------------------------
# Routers
# -----------------------------
app.include_router(scheduler_router)
app.include_router(csv_router)

# -----------------------------
# Frontend (Static Files)
# -----------------------------
# Mount your frontend folder (adjust path if needed)
app.mount("/static", StaticFiles(directory="frontend"), name="static")

# Serve index.html at root
@app.get("/")
async def serve_frontend():
    return FileResponse("frontend/index.html")
