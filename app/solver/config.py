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
