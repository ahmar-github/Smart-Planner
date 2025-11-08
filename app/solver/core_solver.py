from ortools.sat.python import cp_model
from collections import defaultdict
from datetime import timedelta
from .helpers import parse_date, day_name, expand_routines
from .config import WEIGHTS, TIME_LIMIT_DEFAULT, HOURS_PER_SHIFT, NUM_WORKERS, RANDOM_SEED

# -------------------------------
# Main CP-SAT Scheduling Function
# -------------------------------
def solve_schedule(data: dict, time_limit_seconds: int = TIME_LIMIT_DEFAULT):
    # Validate input JSON structure
    if "Users" not in data or "Routines" not in data or "CompanyRules" not in data:
        raise ValueError("Input JSON must contain keys: Users, Routines, CompanyRules")

    # Extract data sections
    users = data["Users"]
    routines = data["Routines"]
    company_rules = data["CompanyRules"]

    # Expand routines (e.g. handle holidays, weekends, etc.)
    routines_expanded = expand_routines(routines, company_rules)

    # Initialize CP-SAT model
    model = cp_model.CpModel()
    x = {}                    # Binary decision vars: (user, routine)
    eligible = defaultdict(list)  # Eligible users for each routine
    unfilled = {}              # Variables for unassigned routines
    pair_scores = {}           # Score tracking for (user, routine)

    # -------------------------------
    # Eligibility & decision variables
    # -------------------------------
    for r in routines_expanded:
        rid = r["RID"]
        for u in users:
            uid = u["UserID"]

            # Role match check
            if u.get("Role") != r["Role"]:
                continue

            # Shift type allowed for this user
            allowed_shifts = u.get("Contract", {}).get("AllowedShifts", [])
            if r["Shift"] not in allowed_shifts:
                continue

            # Weekend & holiday preferences
            if r["IsWeekend"] and not u.get("Wishes", {}).get("PreferWorkingOnWeekendOrPublicHoliday", False):
                continue
            if r["IsHoliday"] and not u.get("Wishes", {}).get("PreferWorkingOnWeekendOrPublicHoliday", False):
                continue

            # Eligible user for this routine
            eligible[rid].append(uid)
            x[(uid, rid)] = model.NewBoolVar(f"x_u{uid}_r{rid}")

    # -------------------------------
    # Each routine must be filled once or marked unfilled
    # -------------------------------
    for r in routines_expanded:
        rid = r["RID"]
        unfilled[rid] = model.NewBoolVar(f"unfilled_r{rid}")
        vars_here = [x[(uid, rid)] for uid in eligible.get(rid, [])]
        model.Add(sum(vars_here) + unfilled[rid] == 1)

    # -------------------------------
    # Night shift constraint: avoid assigning morning next day
    # -------------------------------
    rids_by_date_shift = defaultdict(list)
    for r in routines_expanded:
        rids_by_date_shift[(r["RoutineDate"], r["Shift"])].append(r["RID"])

    for uid in [u["UserID"] for u in users]:
        user_rids = [rid for rid in eligible if uid in eligible[rid]]
        for rid in user_rids:
            r = next(rt for rt in routines_expanded if rt["RID"] == rid)
            if r["Shift"].lower() != "night":
                continue
            next_day = (parse_date(r["RoutineDate"]) + timedelta(days=1)).strftime("%Y-%m-%d")
            morning_rids = rids_by_date_shift.get((next_day, "Morning"), [])
            for mrid in morning_rids:
                if uid in eligible.get(mrid, []):
                    model.Add(x[(uid, rid)] + x[(uid, mrid)] <= 1)

    # -------------------------------
    # Weekly hour limits per user
    # -------------------------------
    for u in users:
        uid = u["UserID"]
        week_map = defaultdict(list)

        for r in routines_expanded:
            rid = r["RID"]
            if uid in eligible.get(rid, []):
                week_key = parse_date(r["RoutineDate"]).isocalendar()[:2]
                week_map[week_key].append(x[(uid, rid)])

        limit = u.get("Contract", {}).get("WeeklyHoursLimit", company_rules.get("MaxWeeklyHours", 40))
        for vars_list in week_map.values():
            model.Add(sum(vars_list) * HOURS_PER_SHIFT <= limit)

    # -------------------------------
    # One shift per user per day
    # -------------------------------
    for u in users:
        uid = u["UserID"]
        by_date = defaultdict(list)
        for r in routines_expanded:
            rid = r["RID"]
            if uid in eligible.get(rid, []):
                by_date[r["RoutineDate"]].append(x[(uid, rid)])
        for vars_list in by_date.values():
            model.Add(sum(vars_list) <= 1)

    # -------------------------------
    # Objective: scoring & soft constraints
    # -------------------------------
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

            # Soft scoring rules
            if r_date in u.get("PlannedHolidays", []):
                score -= WEIGHTS["planned_holiday"]
            if r_shift in wishes.get("PreferShiftForWork", []):
                score += WEIGHTS["preferred_shift"]

            # Prefer working with teammates
            for vid in wishes.get("PreferWorkingWith", []):
                if vid in elig_set:
                    key = (min(uid, vid), max(uid, vid), rid)
                    if key not in pair_pref:
                        pv = model.NewBoolVar(f"pref_{key[0]}_{key[1]}_r{rid}")
                        pair_pref[key] = pv
                        model.Add(pv <= x[(key[0], rid)])
                        model.Add(pv <= x[(key[1], rid)])
                        model.Add(pv >= x[(key[0], rid)] + x[(key[1], rid)] - 1)

            # Conflict users cannot share a shift
            for vid in wishes.get("Conflicts", []):
                if vid in elig_set:
                    key = (min(uid, vid), max(uid, vid), rid)
                    if key not in pair_conf:
                        pv = model.NewBoolVar(f"conf_{key[0]}_{key[1]}_r{rid}")
                        pair_conf[key] = pv
                        model.Add(pv <= x[(key[0], rid)])
                        model.Add(pv <= x[(key[1], rid)])
                        model.Add(pv >= x[(key[0], rid)] + x[(key[1], rid)] - 1)

            # Availability and preferences
            pnad = wishes.get("PreferNotAvailableOnDate", [])
            pnad_dates = {el.get("Date") if isinstance(el, dict) else el for el in pnad}
            if r_date in pnad_dates:
                score -= WEIGHTS["unavailable_date"]

            if u.get("NotAvailableOnDay") and day_name(r_date) == u.get("NotAvailableOnDay"):
                score -= WEIGHTS["unavailable_weekday"]

            if day_name(r_date) in wishes.get("PreferredOffDays", []):
                score -= WEIGHTS["offday_penalty"]
            else:
                score += WEIGHTS["preferred_day_bonus"]

            if (r_is_weekend or r_is_holiday) and wishes.get("PreferWorkingOnWeekendOrPublicHoliday", False):
                score += WEIGHTS["weekend_holiday_bonus"]

            if contract.get("ContractType", "").lower() == "fulltime":
                score += WEIGHTS["fulltime_boost"]

            score += contract.get("WeeklyHoursLimit", company_rules.get("MaxWeeklyHours", 40)) * WEIGHTS["low_hours_boost_unit"]

            pair_scores[(uid, rid)] = score
            objective_terms.append(score * x[(uid, rid)])

    # Add team preference and conflict scores
    for pv in pair_pref.values():
        objective_terms.append(WEIGHTS["prefer_with"] * pv)
    for pv in pair_conf.values():
        objective_terms.append(-WEIGHTS["conflict"] * pv)
    for rid, uvar in unfilled.items():
        objective_terms.append(-WEIGHTS["unfilled_role_penalty"] * uvar)

    # Maximize overall satisfaction
    model.Maximize(sum(objective_terms))

    # -------------------------------
    # Solver configuration & execution
    # -------------------------------
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit_seconds
    solver.parameters.num_search_workers = NUM_WORKERS
    solver.parameters.random_seed = RANDOM_SEED
    status = solver.Solve(model)

    # -------------------------------
    # Extract assigned hours per user (weekly reset)
    # -------------------------------
    # user_week_hours: { user_id: { (year, week): hours } }
    user_week_hours = defaultdict(lambda: defaultdict(int))

    # iterate routines in chronological order so "Hours" reflects hours accumulated in that week up to that assignment
    sorted_routines = sorted(routines_expanded, key=lambda x: parse_date(x["RoutineDate"]))

    for r in sorted_routines:
        rid = r["RID"]
        r_date = parse_date(r["RoutineDate"])
        week_key = r_date.isocalendar()[:2]  # (year, week_number)

        for uid in eligible.get(rid, []):
            if solver.Value(x[(uid, rid)]) == 1:
                # add hours for that user's current week
                user_week_hours[uid][week_key] += HOURS_PER_SHIFT

    # -------------------------------
    # Extract assignments for output (include weekly hours)
    # -------------------------------
    assignments = []
    for r in sorted_routines:
        rid = r["RID"]
        r_date = parse_date(r["RoutineDate"])
        week_key = r_date.isocalendar()[:2]
        assigned_user = None

        for uid in eligible.get(rid, []):
            if solver.Value(x[(uid, rid)]) == 1:
                u = next(uobj for uobj in users if uobj["UserID"] == uid)
                # hours for that user in that ISO week
                hours_this_week = user_week_hours.get(uid, {}).get(week_key, 0)
                assigned_user = {
                    "UserID": u["UserID"],
                    "Name": u.get("Name"),
                    "Hours": hours_this_week
                }
                break

        assignments.append({
            "Date": r["RoutineDate"],
            "Shift": r["Shift"],
            "Role": r["Role"],
            "AssignedUser": assigned_user
        })

    # Final output
    return {"Status": solver.StatusName(status), "Assignments": assignments}
