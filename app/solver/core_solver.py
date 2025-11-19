# app/solver/core_solver.py
from ortools.sat.python import cp_model
from collections import defaultdict
from datetime import timedelta, datetime
from .helpers import parse_date, day_name, expand_routines
from .config import WEIGHTS, TIME_LIMIT_DEFAULT, HOURS_PER_SHIFT, NUM_WORKERS, RANDOM_SEED

_DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
_DAY_TO_INDEX = {d: i for i, d in enumerate(_DAYS)}


# -------------------------
# Utility parsing functions
# -------------------------
def parse_date_string_to_iso(s):
    if not s:
        return None
    s = s.strip()
    try:
        return parse_date(s).strftime("%Y-%m-%d")
    except Exception:
        try:
            return datetime.fromisoformat(s).strftime("%Y-%m-%d")
        except Exception:
            return None


def parse_date_range_list(value):
    if not value:
        return []
    out = set()
    parts = value if isinstance(value, list) else [p.strip() for p in str(value).replace(",", ";").split(";") if p.strip()]
    for part in parts:
        if " to " in part.lower():
            start, end = [parse_date_string_to_iso(x.strip()) for x in part.lower().split(" to ")]
            if start and end:
                d0, d1 = sorted([datetime.fromisoformat(start), datetime.fromisoformat(end)])
                cur = d0
                while cur <= d1:
                    out.add(cur.strftime("%Y-%m-%d"))
                    cur += timedelta(days=1)
        else:
            iso = parse_date_string_to_iso(part)
            if iso:
                out.add(iso)
    return sorted(out)


def _normalize_day_token(tok):
    if not tok:
        return None
    t = tok.strip().lower()[:3]
    fullname = {'monday': 'mon', 'tuesday': 'tue', 'wednesday': 'wed', 'thursday': 'thu',
                'friday': 'fri', 'saturday': 'sat', 'sunday': 'sun'}
    return t if t in _DAYS else fullname.get(tok.strip().lower())


def parse_day_range_list(value):
    if not value:
        return []
    parts = value if isinstance(value, list) else [p.strip() for p in str(value).split(";") if p.strip()]
    days_out = []
    for part in parts:
        subparts = [s.strip() for s in part.split(",") if s.strip()]
        for s in subparts:
            if " to " in s.lower():
                a, b = [x.strip() for x in s.lower().split(" to ")]
                da, db = _normalize_day_token(a), _normalize_day_token(b)
                if not da or not db:
                    continue
                i = _DAY_TO_INDEX[da]
                ib = _DAY_TO_INDEX[db]
                days_out.append(_DAYS[i])
                while i != ib:
                    i = (i + 1) % 7
                    days_out.append(_DAYS[i])
            else:
                d = _normalize_day_token(s)
                if d:
                    days_out.append(d)
    seen = set()
    return [d for d in days_out if not (d in seen or seen.add(d))]


def split_semicolon_list(value):
    if not value:
        return []
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    tokens = []
    for part in str(value).split(";"):
        for sub in part.split(","):
            for sub2 in sub.split("|"):
                tok = sub2.strip()
                if tok:
                    tokens.append(tok)
    seen = set()
    return [t for t in tokens if not (t in seen or seen.add(t))]


def parse_id_list(value):
    if not value:
        return []
    vals = value if isinstance(value, list) else [x.strip() for part in str(value).split(";") for x in part.split(",") if x.strip()]
    seen = set()
    res = []
    for v in vals:
        try:
            i = int(v)
        except Exception:
            try:
                i = int(float(v))
            except Exception:
                continue
        if i not in seen:
            seen.add(i)
            res.append(i)
    return res


# -------------------------
# Group routines: (Date, Shift, Role) -> tasks list, totalhours
# -------------------------
def group_routines_by_day_shift_role(routines):
    groups = {}
    for r in routines:
        # expect r has: RoutineDate / Date, Shift, Role, Task, Hours
        date = r.get("RoutineDate") or r.get("Date")
        shift = r.get("Shift")
        role = r.get("Role")
        task = r.get("Task")
        hours = r.get("Hours", 0)
        key = (date, shift, role)
        if key not in groups:
            groups[key] = {
                "Date": date,
                "Shift": shift,
                "Role": role,
                "Tasks": [],
                "TotalHours": 0.0
            }
        if task is not None:
            groups[key]["Tasks"].append({"Task": task, "Hours": float(hours)})
            groups[key]["TotalHours"] += float(hours)
    # convert to list with RID
    out = []
    rid = 1
    for (date, shift, role), g in sorted(groups.items(), key=lambda kv: (kv[0][0], kv[0][1], kv[0][2])):
        g["RID"] = rid
        out.append(g)
        rid += 1
    return out


# -------------------------
# Main Solver (hard + soft)
# -------------------------
def solve_schedule(data: dict, time_limit_seconds: int = TIME_LIMIT_DEFAULT):
    # required keys
    if not all(k in data for k in ["Users", "Routines", "CompanyRules"]):
        raise ValueError("Input JSON must contain keys: Users, Routines, CompanyRules")

    users = data["Users"]
    routines_raw = data["Routines"]
    company_rules = data["CompanyRules"]

    # normalize user fields (flexible formats)
    for u in users:
        ph = u.get("PlannedHolidays", []) or u.get("PlannedHoliday", [])
        u["_PlannedHolidays"] = parse_date_range_list(ph)
        pnad = u.get("PreferNotAvailableOnDate", []) or u.get("PreferNotAvailableOnDates", [])
        u["_PreferNotAvailableOnDate"] = parse_date_range_list(pnad)
        nad = u.get("NotAvailableOnDay", []) or u.get("NotAvailableOnDays", [])
        u["_NotAvailableOnDays"] = parse_day_range_list(nad)
        pod = u.get("PreferredOffDays", []) or u.get("PreferredOffDay", [])
        u["_PreferredOffDays"] = parse_day_range_list(pod)
        allowed = None
        if isinstance(u.get("Contract", {}), dict):
            allowed = u.get("Contract", {}).get("AllowedShifts", None)
        if allowed is None:
            allowed = u.get("AllowedShifts", None)
        u["_AllowedShifts"] = split_semicolon_list(allowed)
        u["_WorkingDays"] = parse_day_range_list(u.get("WorkingDays", []))
        psf = u.get("PreferShiftForWork", []) or u.get("PreferredShifts", []) or u.get("PreferShift", [])
        u["_PreferShiftForWork"] = split_semicolon_list(psf)
        pww = u.get("PreferWorkingWith", []) or u.get("PreferredTeammates", [])
        u["_PreferWorkingWith"] = parse_id_list(pww)
        conf = u.get("Conflicts", []) or u.get("Conflict", [])
        u["_Conflicts"] = parse_id_list(conf)
        if "Contract" not in u or not isinstance(u["Contract"], dict):
            u["Contract"] = u.get("Contract", {}) or {}

    # expand routines (handle company rules -> adds RoutineDate, IsWeekend, IsHoliday if expand_routines does that)
    routines_expanded = expand_routines(routines_raw, company_rules)

    # Group routines by (Date, Shift, Role) so each group contains all tasks for that combination
    grouped_routines = group_routines_by_day_shift_role(routines_expanded)

    model = cp_model.CpModel()
    x = {}  # decision vars (uid, rid)
    eligible = defaultdict(list)
    unfilled = {}
    pair_pref = {}
    pair_conf = {}
    pair_scores = {}
    objective_terms = []

    # -------------------------------
    # Eligibility & decision variables
    # -------------------------------
    for r in grouped_routines:
        rid = r["RID"]
        for u in users:
            uid = u["UserID"]
            # Role match
            if u.get("Role") != r["Role"]:
                continue

            # Allowed shifts
            allowed_shifts = u.get("_AllowedShifts") or u.get("Contract", {}).get("AllowedShifts", None)
            if allowed_shifts and len(allowed_shifts) > 0 and r["Shift"] not in allowed_shifts:
                continue

            # Weekend & holiday explicit opt-out (if routine carries flags in original company rules you may want to mark them on grouped object)
            # We don't currently have IsWeekend/IsHoliday flags on grouped_routines; try to infer from company_rules if needed
            # (skip this check if not present)
            if r.get("IsWeekend", False) and not u.get("Wishes", {}).get("PreferWorkingOnWeekendOrPublicHoliday", False):
                continue
            if r.get("IsHoliday", False) and not u.get("Wishes", {}).get("PreferWorkingOnWeekendOrPublicHoliday", False):
                continue

            eligible[rid].append(uid)
            x[(uid, rid)] = model.NewBoolVar(f"x_u{uid}_r{rid}")

    # -------------------------------
    # Each grouped routine must be filled once or marked unfilled
    # -------------------------------
    for r in grouped_routines:
        rid = r["RID"]
        unfilled[rid] = model.NewBoolVar(f"unfilled_r{rid}")
        vars_here = [x[(uid, rid)] for uid in eligible.get(rid, [])]
        # if no eligible user, vars_here will be empty; allow unfilled==1 in that case
        model.Add(sum(vars_here) + unfilled[rid] == 1)

    # -------------------------------
    # Soft scoring & pair vars
    # -------------------------------
    for r in grouped_routines:
        rid = r["RID"]
        r_date = r["Date"]
        r_shift = r["Shift"]
        r_is_weekend = r.get("IsWeekend", False)
        r_is_holiday = r.get("IsHoliday", False)
        elig = eligible.get(rid, [])
        elig_set = set(elig)

        for uid in elig:
            uobj = next(uo for uo in users if uo["UserID"] == uid)
            wishes = uobj.get("Wishes", {})
            score = 0

            # planned holidays
            if r_date in uobj.get("_PlannedHolidays", []):
                score -= WEIGHTS.get("planned_holiday", 100)

            # preferred shift
            if r_shift in uobj.get("_PreferShiftForWork", []) or r_shift in wishes.get("PreferShiftForWork", []):
                score += WEIGHTS.get("preferred_shift", 10)

            # not available day
            if day_name(r_date).lower() in [d.lower() for d in uobj.get("_NotAvailableOnDays", [])]:
                score -= WEIGHTS.get("unavailable_weekday", 50)

            # preferred off days
            if day_name(r_date).lower() in [d.lower() for d in uobj.get("_PreferredOffDays", [])]:
                score -= WEIGHTS.get("offday_penalty", 20)
            else:
                score += WEIGHTS.get("preferred_day_bonus", 2)

            # weekend/holiday wishes
            if (r_is_weekend or r_is_holiday) and wishes.get("PreferWorkingOnWeekendOrPublicHoliday", False):
                score += WEIGHTS.get("weekend_holiday_bonus", 5)

            # low-hours boost (encourage those with higher weekly capacity)
            weekly_hours = uobj.get("WeeklyHoursLimit", uobj.get("Contract", {}).get("WeeklyHoursLimit", company_rules.get("MaxWeeklyHours", 40)))
            score += weekly_hours * WEIGHTS.get("low_hours_boost_unit", 0.0)

            # prefer-working-with (pairing)
            for vid in (uobj.get("_PreferWorkingWith") or wishes.get("PreferWorkingWith", [])):
                if vid in elig_set:
                    key = (min(uid, vid), max(uid, vid), rid)
                    if key not in pair_pref:
                        pv = model.NewBoolVar(f"pref_{key[0]}_{key[1]}_r{rid}")
                        pair_pref[key] = pv
                        # pv == 1 iff both assigned to same rid
                        model.Add(pv <= x[(key[0], rid)])
                        model.Add(pv <= x[(key[1], rid)])
                        model.Add(pv >= x[(key[0], rid)] + x[(key[1], rid)] - 1)

            # conflicts (pair)
            for vid in (uobj.get("_Conflicts") or wishes.get("Conflicts", [])):
                if vid in elig_set:
                    key = (min(uid, vid), max(uid, vid), rid)
                    if key not in pair_conf:
                        pv = model.NewBoolVar(f"conf_{key[0]}_{key[1]}_r{rid}")
                        pair_conf[key] = pv
                        model.Add(pv <= x[(key[0], rid)])
                        model.Add(pv <= x[(key[1], rid)])
                        model.Add(pv >= x[(key[0], rid)] + x[(key[1], rid)] - 1)

            pair_scores[(uid, rid)] = score
            objective_terms.append(score * x[(uid, rid)])

    # add pair pref / conf weights
    for pv in pair_pref.values():
        objective_terms.append(WEIGHTS.get("prefer_with", 20) * pv)
    for pv in pair_conf.values():
        objective_terms.append(-WEIGHTS.get("conflict", 100) * pv)
    # unfilled penalty
    for rid, uvar in unfilled.items():
        objective_terms.append(-WEIGHTS.get("unfilled_role_penalty", 500) * uvar)

    # -------------------------------
    # Hard constraints
    # -------------------------------

    # One user per grouped routine is enforced above with sum(vars)+unfilled == 1.
    # We'll also add explicit <=1 to be safe:
    for r in grouped_routines:
        rid = r["RID"]
        vars_here = [x[(uid, rid)] for uid in eligible.get(rid, [])]
        if vars_here:
            model.Add(sum(vars_here) <= 1)

    # Night shift -> avoid assigning same user next morning
    rids_by_date_shift = defaultdict(list)
    for r in grouped_routines:
        rids_by_date_shift[(r["Date"], r["Shift"])].append(r["RID"])

    for uid in [u["UserID"] for u in users]:
        # user relevant rids
        user_rids = [rid for rid in eligible if uid in eligible[rid]]
        for rid in user_rids:
            r = next(rt for rt in grouped_routines if rt["RID"] == rid)
            if r["Shift"].lower() != "night":
                continue
            next_day = (parse_date(r["Date"]) + timedelta(days=1)).strftime("%Y-%m-%d")
            morning_rids = rids_by_date_shift.get((next_day, "Morning"), [])
            for mrid in morning_rids:
                if uid in eligible.get(mrid, []):
                    model.Add(x[(uid, rid)] + x[(uid, mrid)] <= 1)

    # One shift per user per day
    for u in users:
        uid = u["UserID"]
        by_date = defaultdict(list)
        for r in grouped_routines:
            rid = r["RID"]
            if uid in eligible.get(rid, []):
                by_date[r["Date"]].append(x[(uid, rid)])
        for vars_list in by_date.values():
            if vars_list:
                model.Add(sum(vars_list) <= 1)

    # Weekly hour limits per user (use grouped routine total hours)
    for u in users:
        uid = u["UserID"]
        limit_raw = u.get("WeeklyHoursLimit") or u.get("Contract", {}).get("WeeklyHoursLimit")
        if not limit_raw:
            continue
        try:
            limit = int(limit_raw)
        except Exception:
            continue

        week_map = defaultdict(list)
        for r in grouped_routines:
            rid = r["RID"]
            if (uid, rid) not in x:
                continue
            d = parse_date(r["Date"])
            week_key = d.isocalendar()[:2]
            # hours contributed when assigned = group's TotalHours
            week_map[week_key].append((x[(uid, rid)], int(r.get("TotalHours", 0))))

        for vars_list in week_map.values():
            if vars_list:
                # sum(var_i * hours_i) <= limit
                model.Add(sum(v * h for v, h in vars_list) <= limit)

    # -------------------------------
    # Objective & solver params
    # -------------------------------
    model.Maximize(sum(objective_terms))

    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit_seconds
    solver.parameters.num_search_workers = NUM_WORKERS
    solver.parameters.random_seed = RANDOM_SEED

    status = solver.Solve(model)

    # -------------------------------
    # Build output: include all tasks for assigned grouped routine
    # -------------------------------
    sorted_routines = sorted(grouped_routines, key=lambda x: parse_date(x["Date"]))
    assignments = []

    for r in sorted_routines:
        rid = r["RID"]
        assigned_user = None

        if eligible.get(rid):
            for uid in eligible.get(rid, []):
                val = solver.Value(x.get((uid, rid), 0))
                if val == 1:
                    uobj = next(u for u in users if u["UserID"] == uid)
                    assigned_user = {
                        "UserID": uobj["UserID"],
                        "Name": uobj.get("Name"),
                        # keep Hours field for shift nominal value (HOURS_PER_SHIFT) - optional
                        "Hours": HOURS_PER_SHIFT,
                        "Tasks": [{"Task": t["Task"], "Hours": t["Hours"]} for t in r.get("Tasks", [])],
                        "TotalHours": sum(t["Hours"] for t in r.get("Tasks", []))
                    }
                    break

        assignments.append({
            "Date": r["Date"],
            "Shift": r["Shift"],
            "Role": r["Role"],
            "AssignedUser": assigned_user
        })

    return {"Status": solver.StatusName(status), "Assignments": assignments}
