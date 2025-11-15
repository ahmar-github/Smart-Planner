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
    if not s: return None
    s = s.strip()
    try:
        return parse_date(s).strftime("%Y-%m-%d")
    except Exception:
        try:
            return datetime.fromisoformat(s).strftime("%Y-%m-%d")
        except Exception:
            return None

def parse_date_range_list(value):
    if not value: return []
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
    if not tok: return None
    t = tok.strip().lower()[:3]
    fullname = {'monday':'mon','tuesday':'tue','wednesday':'wed','thursday':'thu','friday':'fri','saturday':'sat','sunday':'sun'}
    return t if t in _DAYS else fullname.get(tok.strip().lower())

def parse_day_range_list(value):
    if not value: return []
    parts = value if isinstance(value, list) else [p.strip() for p in str(value).split(";") if p.strip()]
    days_out = []
    for part in parts:
        subparts = [s.strip() for s in part.split(",") if s.strip()]
        for s in subparts:
            if " to " in s.lower():
                a, b = [x.strip() for x in s.lower().split(" to ")]
                da, db = _normalize_day_token(a), _normalize_day_token(b)
                if not da or not db: continue
                i = _DAY_TO_INDEX[da]
                ib = _DAY_TO_INDEX[db]
                days_out.append(_DAYS[i])
                while i != ib:
                    i = (i + 1) % 7
                    days_out.append(_DAYS[i])
            else:
                d = _normalize_day_token(s)
                if d: days_out.append(d)
    seen = set(); return [d for d in days_out if not (d in seen or seen.add(d))]

def split_semicolon_list(value):
    if not value: return []
    if isinstance(value,list): return [str(v).strip() for v in value if str(v).strip()]
    tokens=[]
    for part in str(value).split(";"):
        for sub in part.split(","):
            for sub2 in sub.split("|"):
                tok=sub2.strip()
                if tok: tokens.append(tok)
    seen=set(); return [t for t in tokens if not (t in seen or seen.add(t))]

def parse_id_list(value):
    if not value: return []
    vals = value if isinstance(value,list) else [x.strip() for part in str(value).split(";") for x in part.split(",") if x.strip()]
    seen=set(); res=[]
    for v in vals:
        try: i=int(v)
        except: 
            try: i=int(float(v))
            except: continue
        if i not in seen: seen.add(i); res.append(i)
    return res

# -------------------------
# Main Solver
# -------------------------
def solve_schedule(data: dict, time_limit_seconds: int = TIME_LIMIT_DEFAULT):
    if not all(k in data for k in ["Users","Routines","CompanyRules"]):
        raise ValueError("Input JSON must contain keys: Users, Routines, CompanyRules")

    users, routines, company_rules = data["Users"], data["Routines"], data["CompanyRules"]

    # normalize user fields
    for u in users:
        u["_PlannedHolidays"] = parse_date_range_list(u.get("PlannedHolidays") or u.get("PlannedHoliday"))
        u["_PreferNotAvailableOnDate"] = parse_date_range_list(u.get("PreferNotAvailableOnDate") or u.get("PreferNotAvailableOnDates"))
        u["_NotAvailableOnDays"] = parse_day_range_list(u.get("NotAvailableOnDay") or u.get("NotAvailableOnDays"))
        u["_PreferredOffDays"] = parse_day_range_list(u.get("PreferredOffDays") or u.get("PreferredOffDay"))
        u["_AllowedShifts"] = split_semicolon_list(u.get("AllowedShifts") or u.get("Contract",{}).get("AllowedShifts"))
        u["_WorkingDays"] = parse_day_range_list(u.get("WorkingDays"))
        u["_PreferShiftForWork"] = split_semicolon_list(u.get("PreferShiftForWork") or u.get("PreferredShifts") or u.get("PreferShift"))
        u["_PreferWorkingWith"] = parse_id_list(u.get("PreferWorkingWith") or u.get("PreferredTeammates"))
        u["_Conflicts"] = parse_id_list(u.get("Conflicts") or u.get("Conflict"))
        if "Contract" not in u or not isinstance(u["Contract"],dict): u["Contract"] = u.get("Contract",{}) or {}

    routines_expanded = expand_routines(routines, company_rules)

    model = cp_model.CpModel()
    x = {} ; eligible = defaultdict(list) ; unfilled = {}
    pair_pref = {} ; pair_conf = {} ; pair_scores = {} ; objective_terms = []

    # --- Eligibility & decision vars ---
    for r in routines_expanded:
        rid = r["RID"]
        for u in users:
            uid = u["UserID"]
            if u.get("Role") != r["Role"]: continue
            if u["_AllowedShifts"] and r["Shift"] not in u["_AllowedShifts"]: continue
            if r.get("IsWeekend") and not u.get("Wishes",{}).get("PreferWorkingOnWeekendOrPublicHoliday",False): continue
            if r.get("IsHoliday") and not u.get("Wishes",{}).get("PreferWorkingOnWeekendOrPublicHoliday",False): continue
            eligible[rid].append(uid)
            x[(uid,rid)] = model.NewBoolVar(f"x_u{uid}_r{rid}")

    # --- Soft constraints & scoring ---
    for r in routines_expanded:
        rid, r_date, r_shift = r["RID"], r["RoutineDate"], r["Shift"]
        elig_set = set(eligible.get(rid,[]))
        for uid in eligible.get(rid,[]):
            uobj = next(uobj for uobj in users if uobj["UserID"]==uid)
            wishes = uobj.get("Wishes",{})
            score = 0

            if r_date in uobj["_PlannedHolidays"]: score -= WEIGHTS["planned_holiday"]
            if r_shift in uobj["_PreferShiftForWork"] or r_shift in wishes.get("PreferShiftForWork",[]): score += WEIGHTS["preferred_shift"]
            if day_name(r_date).lower() in [d.lower() for d in uobj["_NotAvailableOnDays"]]: score -= WEIGHTS["unavailable_weekday"]
            if day_name(r_date).lower() in [d.lower() for d in uobj["_PreferredOffDays"]]: score -= WEIGHTS["offday_penalty"]
            else: score += WEIGHTS["preferred_day_bonus"]
            if (r.get("IsWeekend") or r.get("IsHoliday")) and wishes.get("PreferWorkingOnWeekendOrPublicHoliday",False):
                score += WEIGHTS["weekend_holiday_bonus"]

            # Low hours boost
            weekly_hours = uobj.get("WeeklyHoursLimit") or uobj["Contract"].get("WeeklyHoursLimit") or company_rules.get("MaxWeeklyHours",40)
            score += weekly_hours*WEIGHTS.get("low_hours_boost_unit",0)

            # Pair preferences
            for vid in uobj["_PreferWorkingWith"] or wishes.get("PreferWorkingWith",[]):
                if vid in elig_set:
                    key=(min(uid,vid),max(uid,vid),rid)
                    if key not in pair_pref:
                        pv = model.NewBoolVar(f"pref_{key[0]}_{key[1]}_r{rid}")
                        pair_pref[key]=pv
                        model.Add(pv <= x[(key[0],rid)])
                        model.Add(pv <= x[(key[1],rid)])
                        model.Add(pv >= x[(key[0],rid)] + x[(key[1],rid)] - 1)
            # Conflicts
            for vid in uobj["_Conflicts"] or wishes.get("Conflicts",[]):
                if vid in elig_set:
                    key=(min(uid,vid),max(uid,vid),rid)
                    if key not in pair_conf:
                        pv=model.NewBoolVar(f"conf_{key[0]}_{key[1]}_r{rid}")
                        pair_conf[key]=pv
                        model.Add(pv <= x[(key[0],rid)])
                        model.Add(pv <= x[(key[1],rid)])
                        model.Add(pv >= x[(key[0],rid)] + x[(key[1],rid)] - 1)

            pair_scores[(uid,rid)]=score
            objective_terms.append(score*x[(uid,rid)])

    for pv in pair_pref.values(): objective_terms.append(WEIGHTS["prefer_with"]*pv)
    for pv in pair_conf.values(): objective_terms.append(-WEIGHTS["conflict"]*pv)

    # --- Each routine filled once or unfilled ---
    for r in routines_expanded:
        rid=r["RID"]
        unfilled[rid]=model.NewBoolVar(f"unfilled_r{rid}")
        vars_here=[x[(uid,rid)] for uid in eligible.get(rid,[])]
        model.Add(sum(vars_here)+unfilled[rid]==1)
        objective_terms.append(-WEIGHTS["unfilled_role_penalty"]*unfilled[rid])

    # --- Night shift constraint ---
    rids_by_date_shift=defaultdict(list)
    for r in routines_expanded: rids_by_date_shift[(r["RoutineDate"],r["Shift"])].append(r["RID"])
    for uid in [u["UserID"] for u in users]:
        user_rids=[rid for rid in eligible if uid in eligible[rid]]
        for rid in user_rids:
            r = next(rt for rt in routines_expanded if rt["RID"]==rid)
            if r["Shift"].lower()!="night": continue
            next_day=(datetime.fromisoformat(r["RoutineDate"])+timedelta(days=1)).strftime("%Y-%m-%d")
            for mrid in rids_by_date_shift.get((next_day,"Morning"),[]):
                if uid in eligible.get(mrid,[]): model.Add(x[(uid,rid)] + x[(uid,mrid)] <= 1)

    # --- Weekly hour limits ---
    for u in users:
        uid = u["UserID"]
        limit_raw = u.get("WeeklyHoursLimit") or u.get("Contract",{}).get("WeeklyHoursLimit")
        if not limit_raw: continue
        try: limit=int(limit_raw); 
        except: continue
        week_map=defaultdict(list)
        for r in routines_expanded:
            rid=r["RID"]
            if (uid,rid) not in x: continue
            d=parse_date(r["RoutineDate"]) if r["RoutineDate"] else datetime.fromisoformat(r["RoutineDate"])
            week_map[d.isocalendar()[:2]].append(x[(uid,rid)])
        for vars_list in week_map.values():
            if vars_list: model.Add(sum(vars_list)*HOURS_PER_SHIFT <= limit)

    # --- One shift per day per user ---
    for u in users:
        uid=u["UserID"]
        by_date=defaultdict(list)
        for r in routines_expanded:
            rid=r["RID"]
            if uid in eligible.get(rid,[]): by_date[r["RoutineDate"]].append(x[(uid,rid)])
        for vars_list in by_date.values(): model.Add(sum(vars_list)<=1)

    # --- Solve ---
    model.Maximize(sum(objective_terms))
    solver=cp_model.CpSolver()
    solver.parameters.max_time_in_seconds=time_limit_seconds
    solver.parameters.num_search_workers=NUM_WORKERS
    solver.parameters.random_seed=RANDOM_SEED
    status=solver.Solve(model)

    # --- Prepare output with tasks ---
    sorted_routines = sorted(routines_expanded, key=lambda x: parse_date(x["RoutineDate"]))
    assignments = []
    for r in sorted_routines:
        rid = r["RID"]
        assigned_user = None

        # Gather all tasks in this routine
        tasks_for_routine = [t for t in routines_expanded
                             if t["RoutineDate"] == r["RoutineDate"]
                             and t["Shift"] == r["Shift"]
                             and t["Role"] == r["Role"]
                             and "Task" in t]

        if eligible.get(rid):
            for uid in eligible.get(rid, []):
                if solver.Value(x.get((uid, rid), 0)) == 1:
                    uobj = next(u for u in users if u["UserID"] == uid)
                    selected_tasks = []
                    total_hours = 0
                    for t in tasks_for_routine:
                        if total_hours + t["Hours"] <= HOURS_PER_SHIFT:
                            selected_tasks.append({"Task": t["Task"], "Hours": t["Hours"]})
                            total_hours += t["Hours"]
                    assigned_user = {
                        "UserID": uobj["UserID"],
                        "Name": uobj.get("Name"),
                        "Hours": HOURS_PER_SHIFT,
                        "Tasks": selected_tasks,
                        "TotalHours": total_hours
                    }
                    break

        assignments.append({
            "Date": r["RoutineDate"],
            "Shift": r["Shift"],
            "Role": r["Role"],
            "AssignedUser": assigned_user
        })

    return {"Status": solver.StatusName(status), "Assignments": assignments}
