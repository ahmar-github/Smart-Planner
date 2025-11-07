from fastapi import APIRouter, UploadFile, File
from fastapi.responses import JSONResponse
import csv, io, httpx

router = APIRouter()

def parse_csv(file_content: str, file_name: str):
    """Parse CSV into list of dicts and track row-level errors."""
    reader = csv.DictReader(io.StringIO(file_content))
    data = []
    errors = []

    for idx, row in enumerate(reader, start=2):  # start=2 to account for header
        try:
            data.append(row)
        except Exception as e:
            errors.append(f"Error parsing row {idx} in '{file_name}': {e}")
    return data, errors

@router.post("/GenerateShiftPlansfromcsv")
async def upload_and_validate(
    company_rules: UploadFile = File(...),
    routines: UploadFile = File(...),
    users: UploadFile = File(...)
):
    all_errors = {}

    # --- Read files ---
    file_contents = {}
    for file in [company_rules, routines, users]:
        try:
            file_contents[file.filename] = (await file.read()).decode("utf-8")
        except Exception as e:
            all_errors[file.filename] = [f"Failed to read file: {e}"]

    if all_errors:
        return JSONResponse(content={"status": "error", "errors": all_errors}, status_code=400)

    # --- Parse CSVs ---
    company_data, company_errors = parse_csv(file_contents[company_rules.filename], company_rules.filename)
    routines_data, routines_errors = parse_csv(file_contents[routines.filename], routines.filename)
    users_data, users_errors = parse_csv(file_contents[users.filename], users.filename)

    if company_errors:
        all_errors[company_rules.filename] = company_errors
    if routines_errors:
        all_errors[routines.filename] = routines_errors
    if users_errors:
        all_errors[users.filename] = users_errors

    # --- Validate Company Rules ---
    company_rules_dict = {}
    if company_data:
        try:
            company = company_data[0]
            start_date = company.get("StartDate", "").strip()
            end_date = company.get("EndDate", "").strip()
            if not start_date or not end_date:
                all_errors.setdefault(company_rules.filename, []).append("Missing StartDate or EndDate")
            company_rules_dict = {
                "MaxWeeklyHours": int(company.get("MaxWeeklyHours", 50)),
                "PublicHolidays": [d.strip() for d in company.get("PublicHolidays", "").split(";") if d.strip()],
                "WeekendDays": [d.strip() for d in company.get("WeekendDays", "").split(";") if d.strip()],
            }
        except Exception as e:
            all_errors.setdefault(company_rules.filename, []).append(f"Invalid company data: {e}")
    else:
        all_errors.setdefault(company_rules.filename, []).append("Company rules CSV is empty")

    # --- Validate Routines ---
    routines_list = []
    for idx, row in enumerate(routines_data, start=2):
        try:
            if not row.get("RoutineDate") or not row.get("Shift"):
                all_errors.setdefault(routines.filename, []).append(f"Missing RoutineDate or Shift at row {idx}")
            routines_list.append({
                "RoutineDate": row.get("RoutineDate", "").strip(),
                "Shift": row.get("Shift", "").strip(),
                "RequiredRoles": [r.strip() for r in row.get("RequiredRoles", "").split(";") if r.strip()],
            })
        except Exception as e:
            all_errors.setdefault(routines.filename, []).append(f"Error at row {idx}: {e}")

    # --- Validate Users ---
    users_list = []
    for idx, row in enumerate(users_data, start=2):
        try:
            user_id = row.get("UserID")
            name = row.get("Name", "").strip()
            role = row.get("Role", "").strip()
            if not user_id or not name or not role:
                all_errors.setdefault(users.filename, []).append(f"Missing UserID, Name, or Role at row {idx}")
            user = {
                "UserID": int(user_id),
                "Name": name,
                "Role": role,
                "PlannedHolidays": [d.strip() for d in row.get("PlannedHolidays", "").split(";") if d.strip()],
                "NotAvailableOnDay": row.get("NotAvailableOnDay", "").strip(),
                "Contract": {
                    "ContractType": row.get("ContractType", "").strip(),
                    "AllowedShifts": [s.strip() for s in row.get("AllowedShifts", "").split(";") if s.strip()],
                    "WorkingDays": row.get("WorkingDays", "").strip(),
                    "WeeklyHoursLimit": int(row.get("WeeklyHoursLimit", 40)),
                },
                "Wishes": {
                    "PreferShiftForWork": [s.strip() for s in row.get("PreferShiftForWork", "").split(";") if s.strip()],
                    "PreferWorkingWith": [int(x) for x in row.get("PreferWorkingWith", "").split(";") if x.strip().isdigit()],
                    "PreferWorkingOnWeekendOrPublicHoliday": row.get("PreferWorkingOnWeekendOrPublicHoliday", "").lower() == "true",
                    "PreferredOffDays": [d.strip() for d in row.get("PreferredOffDays", "").split(";") if d.strip()],
                    "PreferNotAvailableOnDate": [d.strip() for d in row.get("PreferNotAvailableOnDate", "").split(";") if d.strip()],
                    "Conflicts": [c.strip() for c in row.get("Conflicts", "").split(";") if c.strip()],
                },
            }
            users_list.append(user)
        except Exception as e:
            all_errors.setdefault(users.filename, []).append(f"Invalid user data at row {idx}: {e}")

    # --- Return errors if any ---
    if all_errors:
        return JSONResponse(content={"status": "error", "errors": all_errors}, status_code=400)

    # --- Final Payload ---
    payload = {
        "StartDate": start_date,
        "EndDate": end_date,
        "CompanyRules": company_rules_dict,
        "Routines": routines_list,
        "Users": users_list,
    }

    # --- Call Solver ---
    async with httpx.AsyncClient() as client:
        try:
            response = await client.post("http://127.0.0.1:8000/GenerateShiftPlans", json=payload, timeout=120.0)
            response.raise_for_status()
            return JSONResponse(content=response.json(), status_code=200)
        except httpx.HTTPError as e:
            return JSONResponse(
                content={
                    "error": "Solver API returned error",
                    "status_code": getattr(response, "status_code", 500),
                    "solver_response": getattr(response, "text", str(e)),
                    "sent_payload": payload
                },
                status_code=400
            )
