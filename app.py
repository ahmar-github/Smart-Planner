from fastapi import FastAPI, HTTPException, Request
from ortools.sat.python import cp_model
import json
from collections import defaultdict
from datetime import datetime, timedelta

app = FastAPI(title="CP-SAT Scheduler API")

# ---------------- CONFIG---------------
TIME_LIMIT_DEFAULT = 30
NUM_WORKERS = 8
RANDOM_SEED = 42
HOURS_PER_SHIFT = 8

WEIGHTS = {
    "preferred_shift": 400,
    "prefer_with": 600,
    "conflict": 2000,
    "planned_holiday": 2500,
    "unavailable_date": 2000,
    "unavailable_weekday": 1800,
    "offday_penalty": 1200,
    "preferred_day_bonus": 700,
    "weekend_holiday_bonus": 500,
    "pattern_continuity": 300,
    "fulltime_boost": 200,
    "low_hours_boost_unit": 50,
    "unfilled_role_penalty": 100000,
}


# ---------------- helpers ----------------
def parse_date(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%d")


def day_name(date_str: str) -> str:
    return parse_date(date_str).strftime("%A")


def expand_routines(routines, company_rules):
    expanded = []
    rid = 0
    for r in routines:
        date = r["RoutineDate"]
        is_weekend = day_name(date) in company_rules.get(
            "WeekendDays", ["Saturday", "Sunday"]
        )
        is_holiday = date in company_rules.get("PublicHolidays", [])
        for role in r["RequiredRoles"]:
            expanded.append(
                {
                    "RID": rid,
                    "RoutineDate": date,
                    "Shift": r["Shift"],
                    "Role": role,
                    "IsWeekend": is_weekend,
                    "IsHoliday": is_holiday,
                }
            )
            rid += 1
    return expanded


# ---------------- core solver ----------------
def solve_schedule(data: dict, time_limit_seconds: int = TIME_LIMIT_DEFAULT):
    if "Users" not in data or "Routines" not in data or "CompanyRules" not in data:
        raise ValueError("Input JSON must contain keys: Users, Routines, CompanyRules")

    users = data["Users"]
    routines = data["Routines"]
    company_rules = data["CompanyRules"]

    routines_expanded = expand_routines(routines, company_rules)
    model = cp_model.CpModel()

    x = {}
    eligible = defaultdict(list)
    unfilled = {}
    pair_scores = {}

    # ---------------- Build eligibility ----------------
    for r in routines_expanded:
        rid = r["RID"]
        for u in users:
            uid = u["UserID"]

            # HR2: role match
            if u.get("Role") != r["Role"]:
                continue

            # HR3: allowed shift only
            allowed_shifts = u.get("Contract", {}).get("AllowedShifts", [])
            if r["Shift"] not in allowed_shifts:
                continue

            # HR4: weekend/holiday eligibility
            if r["IsWeekend"]:
                # if weekend and user wishes to work weekends, allow
                if not u.get("Wishes", {}).get(
                    "PreferWorkingOnWeekendOrPublicHoliday", False
                ):
                    continue
            if r["IsHoliday"]:
                # if public holiday and user wishes to work, allow
                if not u.get("Wishes", {}).get(
                    "PreferWorkingOnWeekendOrPublicHoliday", False
                ):
                    continue

            # Company public holidays are NOT assigned unless wish True
            eligible[rid].append(uid)
            x[(uid, rid)] = model.NewBoolVar(f"x_u{uid}_r{rid}")

    # allow unfilled slots
    for r in routines_expanded:
        rid = r["RID"]
        unfilled[rid] = model.NewBoolVar(f"unfilled_r{rid}")

    # HR1: exactly one assigned or unfilled
    for r in routines_expanded:
        rid = r["RID"]
        vars_here = [x[(uid, rid)] for uid in eligible.get(rid, [])]
        model.Add(sum(vars_here) + unfilled[rid] == 1)

    # HR6: night -> next morning restriction
    rids_by_date_shift = defaultdict(list)
    for r in routines_expanded:
        rids_by_date_shift[(r["RoutineDate"], r["Shift"])].append(r["RID"])
    for uid in [u["UserID"] for u in users]:
        user_rids = [rid for rid in eligible if uid in eligible[rid]]
        for rid in user_rids:
            r = next(rt for rt in routines_expanded if rt["RID"] == rid)
            if r["Shift"].lower() != "night":
                continue
            next_day = (parse_date(r["RoutineDate"]) + timedelta(days=1)).strftime(
                "%Y-%m-%d"
            )
            morning_rids = rids_by_date_shift.get((next_day, "Morning"), [])
            for mrid in morning_rids:
                if uid in eligible.get(mrid, []):
                    model.Add(x[(uid, rid)] + x[(uid, mrid)] <= 1)

    # HR5: weekly hours limit per user
    for u in users:
        uid = u["UserID"]
        week_map = defaultdict(list)
        for r in routines_expanded:
            rid = r["RID"]
            if uid in eligible.get(rid, []):
                week_key = parse_date(r["RoutineDate"]).isocalendar()[:2]
                week_map[week_key].append(x[(uid, rid)])
        limit = u.get("Contract", {}).get(
            "WeeklyHoursLimit", company_rules.get("MaxWeeklyHours", 40)
        )
        for vars_list in week_map.values():
            model.Add(sum(vars_list) * HOURS_PER_SHIFT <= limit)

    # one shift per day per user
    for u in users:
        uid = u["UserID"]
        by_date = defaultdict(list)
        for r in routines_expanded:
            rid = r["RID"]
            if uid in eligible.get(rid, []):
                by_date[r["RoutineDate"]].append(x[(uid, rid)])
        for vars_list in by_date.values():
            model.Add(sum(vars_list) <= 1)

    # ---------------- Soft rules scoring ----------------
    pair_pref = {}
    pair_conf = {}
    objective_terms = []

    for r in routines_expanded:
        rid = r["RID"]
        r_date = r["RoutineDate"]
        r_shift = r["Shift"]
        r_is_weekend = r["IsWeekend"]
        r_is_holiday = r["IsHoliday"]

        elig = eligible.get(rid, [])
        elig_set = set(elig)

        for uid in elig:
            u = next(uobj for uobj in users if uobj["UserID"] == uid)
            wishes = u.get("Wishes", {})
            contract = u.get("Contract", {})

            score = 0

            # Soft rules
            if r_date in u.get("PlannedHolidays", []):
                score -= WEIGHTS["planned_holiday"]

            if r_shift in wishes.get("PreferShiftForWork", []):
                score += WEIGHTS["preferred_shift"]

            for vid in wishes.get("PreferWorkingWith", []):
                if vid in elig_set:
                    key = (min(uid, vid), max(uid, vid), rid)
                    if key not in pair_pref:
                        pv = model.NewBoolVar(f"pref_{key[0]}_{key[1]}_r{rid}")
                        pair_pref[key] = pv
                        model.Add(pv <= x[(key[0], rid)])
                        model.Add(pv <= x[(key[1], rid)])
                        model.Add(pv >= x[(key[0], rid)] + x[(key[1], rid)] - 1)

            for vid in wishes.get("Conflicts", []):
                if vid in elig_set:
                    key = (min(uid, vid), max(uid, vid), rid)
                    if key not in pair_conf:
                        pv = model.NewBoolVar(f"conf_{key[0]}_{key[1]}_r{rid}")
                        pair_conf[key] = pv
                        model.Add(pv <= x[(key[0], rid)])
                        model.Add(pv <= x[(key[1], rid)])
                        model.Add(pv >= x[(key[0], rid)] + x[(key[1], rid)] - 1)

            pnad = wishes.get("PreferNotAvailableOnDate", [])
            pnad_dates = set()
            for el in pnad:
                if isinstance(el, dict):
                    pnad_dates.add(el.get("Date"))
                else:
                    pnad_dates.add(el)
            if r_date in pnad_dates:
                score -= WEIGHTS["unavailable_date"]

            if u.get("NotAvailableOnDay") and day_name(r_date) == u.get(
                "NotAvailableOnDay"
            ):
                score -= WEIGHTS["unavailable_weekday"]

            if day_name(r_date) in wishes.get("PreferredOffDays", []):
                score -= WEIGHTS["offday_penalty"]
            else:
                score += WEIGHTS["preferred_day_bonus"]

            if (r_is_weekend or r_is_holiday) and wishes.get(
                "PreferWorkingOnWeekendOrPublicHoliday", False
            ):
                score += WEIGHTS["weekend_holiday_bonus"]

            if contract.get("ContractType", "").lower() == "fulltime":
                score += WEIGHTS["fulltime_boost"]

            score += (
                contract.get(
                    "WeeklyHoursLimit", company_rules.get("MaxWeeklyHours", 40)
                )
                * WEIGHTS["low_hours_boost_unit"]
            )

            pair_scores[(uid, rid)] = score
            objective_terms.append(score * x[(uid, rid)])

    for pv in pair_pref.values():
        objective_terms.append(WEIGHTS["prefer_with"] * pv)
    for pv in pair_conf.values():
        objective_terms.append(-WEIGHTS["conflict"] * pv)
    for rid, uvar in unfilled.items():
        objective_terms.append(-WEIGHTS["unfilled_role_penalty"] * uvar)

    model.Maximize(sum(objective_terms))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit_seconds
    solver.parameters.num_search_workers = NUM_WORKERS
    solver.parameters.random_seed = RANDOM_SEED
    status = solver.Solve(model)

    # ---------------- Build output ----------------
    assigned_pairs = [
        (uid, r["RID"])
        for r in routines_expanded
        for uid in eligible.get(r["RID"], [])
        if solver.Value(x[(uid, r["RID"])]) == 1
    ]

    if assigned_pairs:
        vals = [pair_scores[(uid, rid)] for (uid, rid) in assigned_pairs]
        min_raw, max_raw = min(vals), max(vals)
    else:
        min_raw, max_raw = 0, 0

    assignments = []
    for r in routines_expanded:
        rid = r["RID"]
        assigned_user = None
        for uid in eligible.get(rid, []):
            if solver.Value(x[(uid, rid)]) == 1:
                u = next(uobj for uobj in users if uobj["UserID"] == uid)
                raw = pair_scores.get((uid, rid), 0)
                # normalize only among assigned users
                if max_raw != min_raw:
                    norm = (raw - min_raw) / (max_raw - min_raw) * 100
                else:
                    norm = 100.0
                norm = max(norm, 50.0)
                norm = min(norm, 100.0)
                assigned_user = {
                    "UserID": u["UserID"],
                    "Name": u.get("Name"),
                    "Score": round(norm, 1),
                }
                break
        assignments.append(
            {
                "Date": r["RoutineDate"],
                "Shift": r["Shift"],
                "Role": r["Role"],
                "AssignedUser": assigned_user,  # null if unassigned
            }
        )

    result = {"Status": solver.StatusName(status), "Assignments": assignments}

    return result


# ---------------- FastAPI endpoints ----------------
@app.post("/solve")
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


@app.get("/")
def root():
    return {"message": "CP-SAT Scheduler API. POST /solve with schedule JSON."}
