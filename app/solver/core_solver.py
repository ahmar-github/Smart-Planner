# Updated solver code with per-user WeeklyHoursLimit
from ortools.sat.python import cp_model
from collections import defaultdict
from datetime import timedelta, datetime
from .helpers import parse_date, day_name, expand_routines
from .config import WEIGHTS, TIME_LIMIT_DEFAULT, HOURS_PER_SHIFT, NUM_WORKERS, RANDOM_SEED

_DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
_DAY_TO_INDEX = {d: i for i, d in enumerate(_DAYS)}


def _norm_str(s):
    return s.strip() if isinstance(s, str) else s


def parse_date_string_to_iso(s):
    if not s:
        return None
    s = s.strip()
    try:
        dt = parse_date(s)
        return dt.strftime("%Y-%m-%d")
    except Exception:
        try:
            dt = datetime.fromisoformat(s)
            return dt.strftime("%Y-%m-%d")
        except Exception:
            return None


def parse_date_range_list(value):
    if not value:
        return []
    out = set()
    if isinstance(value, list):
        parts = value
    else:
        value = str(value)
        parts = []
        for p in value.split(";"):
            for sub in p.split(","):
                if sub.strip():
                    parts.append(sub.strip())
    for part in parts:
        part = part.strip()
        if " to " in part.lower():
            tokens = part.lower().split(" to ")
            start = parse_date_string_to_iso(tokens[0])
            end = parse_date_string_to_iso(tokens[1]) if len(tokens) > 1 else start
            if start and end:
                d0 = datetime.fromisoformat(start)
                d1 = datetime.fromisoformat(end)
                if d1 < d0:
                    d0, d1 = d1, d0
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
    t = tok.strip().lower()
    t3 = t[:3]
    for d in _DAYS:
        if t3 == d:
            return d
    fullname_map = {
        'monday': 'mon', 'tuesday': 'tue', 'wednesday': 'wed', 'thursday': 'thu',
        'friday': 'fri', 'saturday': 'sat', 'sunday': 'sun'
    }
    return fullname_map.get(t, None)


def parse_day_range_list(value):
    if not value:
        return []
    parts = value if isinstance(value, list) else [p.strip() for p in str(value).split(";") if p.strip()]
    days_out = []
    for part in parts:
        for sub in [s.strip() for s in part.split(",") if s.strip()]:
            if " to " in sub.lower():
                a, b = [x.strip() for x in sub.lower().split(" to ", 1)]
                da = _normalize_day_token(a)
                db = _normalize_day_token(b)
                if da is None or db is None:
                    continue
                ia = _DAY_TO_INDEX[da]
                ib = _DAY_TO_INDEX[db]
                i = ia
                days_out.append(_DAYS[i])
                while i != ib:
                    i = (i + 1) % 7
                    days_out.append(_DAYS[i])
            else:
                d = _normalize_day_token(sub)
                if d:
                    days_out.append(d)
    seen = set()
    result = []
    for d in days_out:
        if d not in seen:
            seen.add(d)
            result.append(d)
    return result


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
    out = []
    seen = set()
    for t in tokens:
        if t not in seen:
            seen.add(t)
            out.append(t)
    return out


def parse_id_list(value):
    if not value:
        return []
    if isinstance(value, list):
        vals = value
    else:
        vals = []
        for p in str(value).split(";"):
            for sp in p.split(","):
                if sp.strip():
                    vals.append(sp.strip())
    out = []
    for v in vals:
        try:
            out.append(int(v))
        except Exception:
            try:
                out.append(int(float(v)))
            except Exception:
                continue
    seen = set()
    res = []
    for i in out:
        if i not in seen:
            seen.add(i)
            res.append(i)
    return res


def solve_schedule(data: dict, time_limit_seconds: int = TIME_LIMIT_DEFAULT):
    if "Users" not in data or "Routines" not in data or "CompanyRules" not in data:
        raise ValueError("Input JSON must contain keys: Users, Routines, CompanyRules")

    users = data["Users"]
    routines = data["Routines"]
    company_rules = data["CompanyRules"]

    # Normalize user data fields
    for u in users:
        u["_PlannedHolidays"] = parse_date_range_list(u.get("PlannedHolidays", []) or u.get("PlannedHoliday", []))
        u["_PreferNotAvailableOnDate"] = parse_date_range_list(u.get("PreferNotAvailableOnDate", []) or u.get("PreferNotAvailableOnDates", []))
        u["_NotAvailableOnDays"] = parse_day_range_list(u.get("NotAvailableOnDay", []) or u.get("NotAvailableOnDays", []))
        u["_PreferredOffDays"] = parse_day_range_list(u.get("PreferredOffDays", []) or u.get("PreferredOffDay", []))
        u["_AllowedShifts"] = split_semicolon_list(u.get("AllowedShifts", []))
        u["_WorkingDays"] = parse_day_range_list(u.get("WorkingDays", []))
        u["_PreferShiftForWork"] = split_semicolon_list(u.get("PreferShiftForWork", []) or u.get("PreferredShifts", []) or u.get("PreferShift", []))
        u["_PreferWorkingWith"] = parse_id_list(u.get("PreferWorkingWith", []) or u.get("PreferredTeammates", []))
        u["_Conflicts"] = parse_id_list(u.get("Conflicts", []) or u.get("Conflict", []))

    routines_expanded = expand_routines(routines, company_rules)

    model = cp_model.CpModel()
    x = {}
    eligible = defaultdict(list)
    unfilled = {}
    pair_pref = {}
    pair_conf = {}
    objective_terms = []

    # Eligibility constraints and variables
    for r in routines_expanded:
        rid = r["RID"]
        for u in users:
            uid = u["UserID"]
            if u.get("Role") != r["Role"]:
                continue
            allowed_shifts = u.get("_AllowedShifts") or None
            if allowed_shifts is not None and r["Shift"] not in allowed_shifts:
                continue
            if r.get("IsWeekend", False) and not u.get("Wishes", {}).get("PreferWorkingOnWeekendOrPublicHoliday", False):
                continue
            if r.get("IsHoliday", False) and not u.get("Wishes", {}).get("PreferWorkingOnWeekendOrPublicHoliday", False):
                continue
            eligible[rid].append(uid)
            x[(uid, rid)] = model.NewBoolVar(f"x_u{uid}_r{rid}")

    # Pair preferences and conflicts + scoring
    for r in routines_expanded:
        rid = r["RID"]
        elig = eligible.get(rid, [])
        elig_set = set(elig)
        r_date = r["RoutineDate"]
        r_shift = r["Shift"]
        r_is_weekend = r.get("IsWeekend", False)
        r_is_holiday = r.get("IsHoliday", False)

        for uid in elig:
            u = next(uobj for uobj in users if uobj["UserID"] == uid)
            wishes = u.get("Wishes", {})
            score = 0

            if r_date in u.get("_PlannedHolidays", []):
                score -= WEIGHTS["planned_holiday"]

            if r_shift in u.get("_PreferShiftForWork", []) or r_shift in wishes.get("PreferShiftForWork", []):
                score += WEIGHTS["preferred_shift"]

            # Pair preferences
            for vid in u.get("_PreferWorkingWith", []) or wishes.get("PreferWorkingWith", []):
                if vid in elig_set:
                    key = (min(uid, vid), max(uid, vid), rid)
                    if key not in pair_pref:
                        pv = model.NewBoolVar(f"pref_{key[0]}_{key[1]}_r{rid}")
                        pair_pref[key] = pv
                        model.Add(pv <= x[(key[0], rid)])
                        model.Add(pv <= x[(key[1], rid)])
                        model.Add(pv >= x[(key[0], rid)] + x[(key[1], rid)] - 1)

            # Pair conflicts
            for vid in u.get("_Conflicts", []) or wishes.get("Conflicts", []):
                if vid in elig_set:
                    key = (min(uid, vid), max(uid, vid), rid)
                    if key not in pair_conf:
                        pv = model.NewBoolVar(f"conf_{key[0]}_{key[1]}_r{rid}")
                        pair_conf[key] = pv
                        model.Add(pv <= x[(key[0], rid)])
                        model.Add(pv <= x[(key[1], rid)])
                        model.Add(pv >= x[(key[0], rid)] + x[(key[1], rid)] - 1)

            if r_date in u.get("_PreferNotAvailableOnDate", []):
                score -= WEIGHTS["unavailable_date"]

            if day_name(r_date).lower() in [d.lower() for d in u.get("_NotAvailableOnDays", [])]:
                score -= WEIGHTS["unavailable_weekday"]

            if day_name(r_date).lower() in [d.lower() for d in u.get("_PreferredOffDays", [])]:
                score -= WEIGHTS["offday_penalty"]
            else:
                score += WEIGHTS["preferred_day_bonus"]

            if (r_is_weekend or r_is_holiday) and wishes.get("PreferWorkingOnWeekendOrPublicHoliday", False):
                score += WEIGHTS["weekend_holiday_bonus"]

            objective_terms.append(score * x[(uid, rid)])

    for pv in pair_pref.values():
        objective_terms.append(WEIGHTS["prefer_with"] * pv)
    for pv in pair_conf.values():
        objective_terms.append(-WEIGHTS["conflict"] * pv)

    # Fill constraints
    for r in routines_expanded:
        rid = r["RID"]
        unfilled[rid] = model.NewBoolVar(f"unfilled_r{rid}")
        vars_here = [x[(uid, rid)] for uid in eligible.get(rid, [])]
        model.Add(sum(vars_here) + unfilled[rid] == 1)
        objective_terms.append(-WEIGHTS["unfilled_role_penalty"] * unfilled[rid])

    # Night shift constraint
    rids_by_date_shift = defaultdict(list)
    for r in routines_expanded:
        rids_by_date_shift[(r["RoutineDate"], r["Shift"])].append(r["RID"])
    for uid in [u["UserID"] for u in users]:
        user_rids = [rid for rid in eligible if uid in eligible[rid]]
        for rid in user_rids:
            r = next(rt for rt in routines_expanded if rt["RID"] == rid)
            if r["Shift"].lower() != "night":
                continue
            next_day = (datetime.fromisoformat(r["RoutineDate"]) + timedelta(days=1)).strftime("%Y-%m-%d")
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
        limit_raw = u.get("WeeklyHoursLimit")
        if limit_raw is None:
            continue
        try:
            limit = int(limit_raw)
            if limit <= 0:
                continue
        except Exception:
            continue

        for r in routines_expanded:
            rid = r["RID"]
            if (uid, rid) not in x:
                continue
            try:
                d = parse_date(r["RoutineDate"])
            except Exception:
                try:
                    d = datetime.fromisoformat(r["RoutineDate"])
                except Exception:
                    continue
            week_key = d.isocalendar()[:2]
            week_map[week_key].append(x[(uid, rid)])

        for vars_list in week_map.values():
            if vars_list:
                model.Add(sum(vars_list) * HOURS_PER_SHIFT <= limit)

    # One shift per day per user
    for u in users:
        uid = u["UserID"]
        by_date = defaultdict(list)
        for r in routines_expanded:
            rid = r["RID"]
            if uid in eligible.get(rid, []):
                by_date[r["RoutineDate"]].append(x[(uid, rid)])
        for vars_list in by_date.values():
            model.Add(sum(vars_list) <= 1)

    # Solve
    model.Maximize(sum(objective_terms))
    solver = cp_model.CpSolver()
    solver.parameters.max_time_in_seconds = time_limit_seconds
    solver.parameters.num_search_workers = NUM_WORKERS
    solver.parameters.random_seed = RANDOM_SEED
    status = solver.Solve(model)

    # Prepare output
    sorted_routines = sorted(routines_expanded, key=lambda x: parse_date(x["RoutineDate"]))
    assignments = []
    for r in sorted_routines:
        rid = r["RID"]
        assigned_user = None
        for uid in eligible.get(rid, []):
            if solver.Value(x.get((uid, rid), 0)) == 1:
                u = next(uobj for uobj in users if uobj["UserID"] == uid)
                assigned_user = {"UserID": u["UserID"], "Name": u.get("Name"), "Hours": HOURS_PER_SHIFT}
                break
        assignments.append({"Date": r["RoutineDate"], "Shift": r["Shift"], "Role": r["Role"], "AssignedUser": assigned_user})

    return {"Status": solver.StatusName(status), "Assignments": assignments}
