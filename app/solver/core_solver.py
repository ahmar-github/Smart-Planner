from ortools.sat.python import cp_model
from collections import defaultdict
from datetime import timedelta, datetime
from .helpers import parse_date, day_name, expand_routines
from .config import WEIGHTS, TIME_LIMIT_DEFAULT, HOURS_PER_SHIFT, NUM_WORKERS, RANDOM_SEED

# -------------------------------
# Helper parsing utilities
# -------------------------------

# canonical short day names we'll use (lowercase)
_DAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
_DAY_TO_INDEX = {d: i for i, d in enumerate(_DAYS)}

def _norm_str(s):
    return s.strip() if isinstance(s, str) else s

def parse_date_string_to_iso(s):
    """
    Accepts a date string like '2025-01-10' or other formats parse_date supports.
    Returns ISO 'YYYY-MM-DD' string using parse_date helper.
    """
    if not s:
        return None
    s = s.strip()
    try:
        dt = parse_date(s)
        return dt.strftime("%Y-%m-%d")
    except Exception:
        # fallback: try python parse
        try:
            dt = datetime.fromisoformat(s)
            return dt.strftime("%Y-%m-%d")
        except Exception:
            return None

def parse_date_range_list(value):
    """
    Accept input formats:
      - "2025-01-10 to 2025-01-18"  (inclusive range)
      - "2025-01-26;2025-01-18"     (semicolon separated single dates)
      - ["2025-01-10 to 2025-01-12", "2025-01-20"]  (list mixed)
      - single date "2025-01-10"
    Returns a list of ISO date strings (YYYY-MM-DD).
    """
    if not value:
        return []
    out = set()

    if isinstance(value, list):
        parts = value
    else:
        # allow commas too
        value = str(value)
        # split semicolon first; also allow commas
        parts = []
        for p in value.split(";"):
            for sub in p.split(","):
                if sub.strip():
                    parts.append(sub.strip())

    for part in parts:
        part = part.strip()
        if " to " in part.lower():
            # range
            tokens = part.lower().split(" to ")
            start = parse_date_string_to_iso(tokens[0])
            end = parse_date_string_to_iso(tokens[1]) if len(tokens) > 1 else start
            if start and end:
                d0 = datetime.fromisoformat(start)
                d1 = datetime.fromisoformat(end)
                if d1 < d0:
                    # swap if wrong order
                    d0, d1 = d1, d0
                cur = d0
                while cur <= d1:
                    out.add(cur.strftime("%Y-%m-%d"))
                    cur = cur + timedelta(days=1)
        else:
            iso = parse_date_string_to_iso(part)
            if iso:
                out.add(iso)
    return sorted(out)

def _normalize_day_token(tok):
    """
    Normalize day tokens like 'Mon', 'monday' -> short lowercase 'mon'
    """
    if not tok:
        return None
    t = tok.strip().lower()
    # accept three-letter or full names
    t3 = t[:3]
    for d in _DAYS:
        if t3 == d:
            return d
    # maybe user wrote full name
    fullname_map = {
        'monday': 'mon', 'tuesday': 'tue', 'wednesday': 'wed', 'thursday': 'thu',
        'friday': 'fri', 'saturday': 'sat', 'sunday': 'sun'
    }
    return fullname_map.get(t, None)

def parse_day_range_list(value):
    """
    Accept formats:
      - "Sun to Thu"
      - "Tue;Thu" or "Tue,Thu"
      - "Tue to Fri; Mon" mixed
      - ["Tue to Thu", "Sat"]
    Returns a set/list of short day strings like ['sun','mon','tue','wed','thu']
    """
    if not value:
        return []

    parts = value if isinstance(value, list) else [p.strip() for p in str(value).split(";") if p.strip()]
    days_out = []
    for part in parts:
        # allow comma inside part too
        for sub in [s.strip() for s in part.split(",") if s.strip()]:
            if " to " in sub.lower():
                a, b = [x.strip() for x in sub.lower().split(" to ", 1)]
                da = _normalize_day_token(a)
                db = _normalize_day_token(b)
                if da is None or db is None:
                    continue
                ia = _DAY_TO_INDEX[da]
                ib = _DAY_TO_INDEX[db]
                # iterate circularly
                i = ia
                days_out.append(_DAYS[i])
                while i != ib:
                    i = (i + 1) % 7
                    days_out.append(_DAYS[i])
            else:
                d = _normalize_day_token(sub)
                if d:
                    days_out.append(d)
    # unique preserve order
    seen = set()
    result = []
    for d in days_out:
        if d not in seen:
            seen.add(d)
            result.append(d)
    return result

def split_semicolon_list(value):
    """
    Generic split for fields like AllowedShifts, PreferShiftForWork:
    accepts "Evening;Morning" or ["Evening","Morning"] or "Morning"
    returns list of stripped tokens.
    """
    if not value:
        return []
    if isinstance(value, list):
        return [str(v).strip() for v in value if str(v).strip()]
    # split on ; or , or |
    tokens = []
    for part in str(value).split(";"):
        for sub in part.split(","):
            for sub2 in sub.split("|"):
                tok = sub2.strip()
                if tok:
                    tokens.append(tok)
    # unique preserve order
    out = []
    seen = set()
    for t in tokens:
        if t not in seen:
            seen.add(t)
            out.append(t)
    return out

def parse_id_list(value):
    """
    Parse semicolon/comma separated string of IDs like "40;21;22" -> [40,21,22]
    Accept numeric strings and lists
    """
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
            # ignore non-int gracefully
            try:
                out.append(int(float(v)))
            except Exception:
                continue
    # unique preserve order
    seen = set()
    res = []
    for i in out:
        if i not in seen:
            seen.add(i)
            res.append(i)
    return res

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

    # Normalize user fields according to your requested flexible formats
    # This does not modify other logic; it only ensures consistent shapes below.
    for u in users:
        # PlannedHolidays: range(s) or semicolon-separated -> list of ISO dates
        ph = u.get("PlannedHolidays", []) or u.get("PlannedHoliday", [])  # tolerate alternate key
        u["_PlannedHolidays"] = parse_date_range_list(ph)

        # PreferNotAvailableOnDate: same format as PlannedHolidays
        pnad = u.get("PreferNotAvailableOnDate", []) or u.get("PreferNotAvailableOnDates", [])
        u["_PreferNotAvailableOnDate"] = parse_date_range_list(pnad)

        # NotAvailableOnDay: can be a single day, range like "Sun to Thu", semicolon separated
        nad = u.get("NotAvailableOnDay", []) or u.get("NotAvailableOnDays", [])
        u["_NotAvailableOnDays"] = parse_day_range_list(nad)

        # PreferredOffDays: may be range style like NotAvailableOnDay
        pod = u.get("PreferredOffDays", []) or u.get("PreferredOffDay", [])
        u["_PreferredOffDays"] = parse_day_range_list(pod)

        # AllowedShifts: "Evening;Morning" -> list
        allowed = None
        # older code used Contract -> AllowedShifts, but user message suggests AllowedShifts top-level or under Contract
        if isinstance(u.get("Contract", {}), dict):
            allowed = u.get("Contract", {}).get("AllowedShifts", None)
        if allowed is None:
            allowed = u.get("AllowedShifts", None)
        u["_AllowedShifts"] = split_semicolon_list(allowed)

        # WorkingDays: similar to day ranges (e.g. "Tue to Wed" or "Thu to Sun;Mon")
        wd = u.get("WorkingDays", [])
        u["_WorkingDays"] = parse_day_range_list(wd)

        # PreferShiftForWork: multiple allowed
        psf = u.get("PreferShiftForWork", []) or u.get("PreferredShifts", []) or u.get("PreferShift", [])
        u["_PreferShiftForWork"] = split_semicolon_list(psf)

        # PreferWorkingWith: "40;21;22" -> [40,21,22]
        pww = u.get("PreferWorkingWith", []) or u.get("PreferredTeammates", [])
        u["_PreferWorkingWith"] = parse_id_list(pww)

        # Conflicts: semicolon separated ids
        conf = u.get("Conflicts", []) or u.get("Conflict", [])
        u["_Conflicts"] = parse_id_list(conf)

        # PreferredOffDays might already be set above; ensure it's list
        # Ensure Contract exists as dict so previous logic can access WeeklyHoursLimit etc.
        if "Contract" not in u or not isinstance(u["Contract"], dict):
            u["Contract"] = u.get("Contract", {}) or {}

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
            allowed_shifts = u.get("Contract", {}).get("AllowedShifts", None)
            # prefer parsed field if present
            parsed_allowed = u.get("_AllowedShifts")
            if parsed_allowed:
                allowed_shifts = parsed_allowed
            # if still None, interpret empty as allow none (skip)
            if not allowed_shifts:
                # treat missing AllowedShifts as no restrictions? 
                # To keep previous behavior, if Contract has AllowedShifts list use it,
                # otherwise if allowed_shifts is None treat as allowed any shift.
                # Here we'll treat None/empty as allow any shift. (matches many setups)
                allowed_shifts = None

            if allowed_shifts is not None and r["Shift"] not in allowed_shifts:
                continue

            # Weekend & holiday preferences
            if r.get("IsWeekend", False) and not u.get("Wishes", {}).get("PreferWorkingOnWeekendOrPublicHoliday", False):
                # if user explicitly doesn't prefer weekends, skip
                # (keeps original logic)
                continue
            if r.get("IsHoliday", False) and not u.get("Wishes", {}).get("PreferWorkingOnWeekendOrPublicHoliday", False):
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
        r_is_weekend = r.get("IsWeekend", False)
        r_is_holiday = r.get("IsHoliday", False)
        elig = eligible.get(rid, [])
        elig_set = set(elig)

        for uid in elig:
            u = next(uobj for uobj in users if uobj["UserID"] == uid)
            wishes = u.get("Wishes", {})
            contract = u.get("Contract", {})
            score = 0

            # Soft scoring rules
            if r_date in u.get("_PlannedHolidays", []):
                score -= WEIGHTS["planned_holiday"]
            if r_shift in u.get("_PreferShiftForWork", []) or r_shift in wishes.get("PreferShiftForWork", []):
                score += WEIGHTS["preferred_shift"]

            # Prefer working with teammates
            for vid in u.get("_PreferWorkingWith", []) or wishes.get("PreferWorkingWith", []):
                # vid might be int; ensure membership check in elig_set uses int
                if vid in elig_set:
                    key = (min(uid, vid), max(uid, vid), rid)
                    if key not in pair_pref:
                        pv = model.NewBoolVar(f"pref_{key[0]}_{key[1]}_r{rid}")
                        pair_pref[key] = pv
                        model.Add(pv <= x[(key[0], rid)])
                        model.Add(pv <= x[(key[1], rid)])
                        model.Add(pv >= x[(key[0], rid)] + x[(key[1], rid)] - 1)

            # Conflict users cannot share a shift
            for vid in u.get("_Conflicts", []) or wishes.get("Conflicts", []):
                if vid in elig_set:
                    key = (min(uid, vid), max(uid, vid), rid)
                    if key not in pair_conf:
                        pv = model.NewBoolVar(f"conf_{key[0]}_{key[1]}_r{rid}")
                        pair_conf[key] = pv
                        model.Add(pv <= x[(key[0], rid)])
                        model.Add(pv <= x[(key[1], rid)])
                        model.Add(pv >= x[(key[0], rid)] + x[(key[1], rid)] - 1)

            # Availability and preferences
            pnad_dates = set(u.get("_PreferNotAvailableOnDate", []))
            # if stored as dicts in older schema, try to coerce
            # (your earlier code handled dict elements; keep backward compatibility)
            if not pnad_dates:
                pnad_raw = wishes.get("PreferNotAvailableOnDate", []) or wishes.get("PreferNotAvailableOnDates", [])
                pnad_dates = set(parse_date_range_list(pnad_raw))

            if r_date in pnad_dates:
                score -= WEIGHTS["unavailable_date"]

            # NotAvailableOnDay: now supports multiple days
            if day_name(r_date).lower() in [d.lower() for d in u.get("_NotAvailableOnDays", [])]:
                score -= WEIGHTS["unavailable_weekday"]

            if day_name(r_date).lower() in [d.lower() for d in u.get("_PreferredOffDays", []) or u.get("_PreferredOffDays", [])]:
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
    # Extract assignments for output (per shift hours)
    # -------------------------------
    sorted_routines = sorted(routines_expanded, key=lambda x: parse_date(x["RoutineDate"]))
    assignments = []

    for r in sorted_routines:
        rid = r["RID"]
        assigned_user = None

        for uid in eligible.get(rid, []):
            if solver.Value(x[(uid, rid)]) == 1:
                u = next(uobj for uobj in users if uobj["UserID"] == uid)
                assigned_user = {
                    "UserID": u["UserID"],
                    "Name": u.get("Name"),
                    "Hours": HOURS_PER_SHIFT  # Updated: per shift hours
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
