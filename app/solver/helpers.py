from datetime import datetime

def parse_date(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%d")

def day_name(date_str: str) -> str:
    return parse_date(date_str).strftime("%A")

def expand_routines(routines, company_rules):
    expanded = []
    rid = 0
    for r in routines:
        date = r["RoutineDate"]
        is_weekend = day_name(date) in company_rules.get("WeekendDays", ["Saturday", "Sunday"])
        is_holiday = date in company_rules.get("PublicHolidays", [])
        for role in r["RequiredRoles"]:
            expanded.append({
                "RID": rid,
                "RoutineDate": date,
                "Shift": r["Shift"],
                "Role": role,
                "IsWeekend": is_weekend,
                "IsHoliday": is_holiday,
            })
            rid += 1
    return expanded
