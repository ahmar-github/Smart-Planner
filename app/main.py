from fastapi import FastAPI
from fastapi.staticfiles import StaticFiles
from fastapi.responses import FileResponse
from fastapi.middleware.cors import CORSMiddleware
from app.routes.csv_upload import router as csv_router
from app.routes.endpoints import router as scheduler_router
import os

# Import your API routes if you have them
# from routes import endpoints

app = FastAPI(title="My FastAPI App")
app.include_router(csv_router)
# Enable CORS if frontend calls APIs via JS fetch
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # Change to your frontend domain in production
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount frontend folder as static files
app.mount("/static", StaticFiles(directory="frontend"), name="static")

# Serve main index.html at root
@app.get("/")
def serve_index():
    return FileResponse("frontend/index.html")

app.include_router(scheduler_router)
