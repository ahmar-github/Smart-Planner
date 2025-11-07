from fastapi import APIRouter, HTTPException, Request
from app.solver.core_solver import solve_schedule

router = APIRouter()

@router.get("/")
def root():
    return {"message": "CP-SAT Scheduler API. POST /solve with schedule JSON."}

@router.post("/GenerateShiftPlans")
async def solve_endpoint(request: Request):
    try:
        data = await request.json()
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Invalid JSON body: {e}")
    try:
        result = solve_schedule(data, time_limit_seconds=30)
    except ValueError as ve:
        raise HTTPException(status_code=400, detail=str(ve))
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Solver failed: {e}")
    return result
