# server/api_shiftplanner.py
from fastapi import APIRouter, UploadFile, File
from fastapi.responses import JSONResponse
import csv, io, httpx
from datetime import datetime
from app.solver.core_solver import solve_schedule

# your OR-Tools solver function

router = APIRouter()

# --- CSV parsing ---
def parse_csv(file_content: str, file_name: str):
    reader = csv.DictReader(io.StringIO(file_content))
    data, errors = [], []
    for idx, row in enumerate(reader, start=2):
        try:
            data.append(row)
        except Exception as e:
            errors.append(f"Error parsing row {idx} in '{file_name}': {e}")
    return data, errors

# --- Endpoint ---
@router.post("/GenerateShiftPlansfromcsv")
async def upload_and_validate(
    company_rules: UploadFile = File(...),
    routines: UploadFile = File(...),
    users: UploadFile = File(...)
):
    all_errors = {}
    file_contents = {}

    # Read files
    for file in [company_rules, routines, users]:
        try:
            file_contents[file.filename] = (await file.read()).decode("utf-8")
        except Exception as e:
            all_errors[file.filename] = [f"Failed to read file: {e}"]

    if all_errors:
        return JSONResponse({"status": "error", "errors": all_errors}, status_code=400)

    # Parse CSVs
    company_data, company_errors = parse_csv(file_contents[company_rules.filename], company_rules.filename)
    routines_data, routines_errors = parse_csv(file_contents[routines.filename], routines.filename)
    users_data, users_errors = parse_csv(file_contents[users.filename], users.filename)

    if company_errors: all_errors[company_rules.filename] = company_errors
    if routines_errors: all_errors[routines.filename] = routines_errors
    if users_errors: all_errors[users.filename] = users_errors

    if all_errors:
        return JSONResponse({"status": "error", "errors": all_errors}, status_code=400)

    # --- Prepare company rules ---
    try:
        company = company_data[0]
        start_date = company.get("StartDate", "").strip()
        end_date = company.get("EndDate", "").strip()
        if not start_date or not end_date:
            raise ValueError("Missing StartDate or EndDate")
        company_rules_dict = {
            "PublicHolidays": [d.strip() for d in company.get("PublicHolidays","").split(";") if d.strip()],
            "WeekendDays": [d.strip() for d in company.get("WeekendDays","").split(";") if d.strip()],
        }
    except Exception as e:
        return JSONResponse({"status": "error", "errors": {company_rules.filename: [str(e)]}}, status_code=400)

    # --- Parse routines ---
    routines_list = []
    for idx, row in enumerate(routines_data, start=2):
        try:
            date = (row.get("Date") or "").strip()
            shift = (row.get("Shift") or "").strip()
            role = (row.get("Role") or "").strip()
            task = (row.get("Task") or "").strip()
            hours_raw = (row.get("Hours") or "").strip()
            if not date or not shift or not role or not task or not hours_raw:
                continue
            hours = float(hours_raw)
            routines_list.append({
                "Date": date,
                "Shift": shift,
                "Role": role,
                "Task": task,
                "Hours": hours
            })
        except Exception as e:
            continue

    # --- Parse users ---
    users_list = []
    for idx, row in enumerate(users_data, start=2):
        try:
            user_id = row.get("UserID")
            name = (row.get("Name") or "").strip()
            role = (row.get("Role") or "").strip()
            if not user_id or not name or not role:
                continue
            users_list.append({
                "UserID": int(user_id),
                "Name": name,
                "Role": role,
                "PlannedHolidays": [d.strip() for d in row.get("PlannedHolidays","").split(";") if d.strip()],
                "NotAvailableOnDay": row.get("NotAvailableOnDay","").strip(),
                "AllowedShifts": [s.strip() for s in row.get("AllowedShifts","").split(";") if s.strip()],
                "WorkingDays": row.get("WorkingDays","").strip(),
                "WeeklyHoursLimit": int(row.get("WeeklyHoursLimit",40)),
                "Wishes": {
                    "PreferShiftForWork": [s.strip() for s in row.get("PreferShiftForWork","").split(";") if s.strip()],
                    "PreferWorkingWith": [int(x) for x in row.get("PreferWorkingWith","").split(";") if x.strip().isdigit()],
                    "PreferWorkingOnWeekendOrPublicHoliday": row.get("PreferWorkingOnWeekendOrPublicHoliday","").lower()=="true",
                    "PreferredOffDays": [d.strip() for d in row.get("PreferredOffDays","").split(";") if d.strip()],
                    "PreferNotAvailableOnDate": [d.strip() for d in row.get("PreferNotAvailableOnDate","").split(";") if d.strip()],
                    "Conflicts": [c.strip() for c in row.get("Conflicts","").split(";") if c.strip()],
                }
            })
        except:
            continue

    # --- Build payload ---
    payload = {
        "StartDate": start_date,
        "EndDate": end_date,
        "CompanyRules": company_rules_dict,
        "Routines": routines_list,
        "Users": users_list
    }

    # --- Call OR-Tools solver ---
    try:
        result = solve_schedule(payload)
        # --- Ensure Tasks array is present for frontend ---
        for a in result["Assignments"]:
            if a.get("AssignedUser") and "Tasks" not in a["AssignedUser"]:
                # If only Hours exist, create dummy task
                a["AssignedUser"]["Tasks"] = [{"Task": a["Role"], "Hours": a["AssignedUser"].get("Hours",0)}]
                a["AssignedUser"]["TotalHours"] = sum(t["Hours"] for t in a["AssignedUser"]["Tasks"])
        return JSONResponse(content=result)
    except Exception as e:
        return JSONResponse({"status":"error","error":str(e),"sent_payload":payload}, status_code=500)


