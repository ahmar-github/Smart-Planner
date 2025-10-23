
CP-SAT Scheduler API

A FastAPI-based scheduling system using   Google OR-Tools (CP-SAT solver)  .  
It automatically assigns users to shifts based on skills, preferences, conflicts, and availability — returning the best possible match with percentage scores.


Features
- Uses CP-SAT optimization for shift scheduling  
- Considers both   hard and soft rules    
- Supports user availability, shift preferences, and conflicts  
- Returns normalized   match scores (50%–100%)    
- Accepts and returns clean   JSON   format  

Project Structure     
app/
├── main.py
├── routes/
│    └── endpoints.py
└── solver/
├── core_solver.py
├── helpers.py
└── config.py
run.py
requirements.txt


Run Locally
pip install -r requirements.txt
python run.py
        

Open in browser or Postman:
  Root:
    GET  http://127.0.0.1:8000/   → returns  “API is running” 
  Solve route:
    POST http://127.0.0.1:8000/solve   → takes JSON input

Example Input

      json
{
  "Users": [
    {
      "UserID": 1,
      "Name": "Alice",
      "Skills": ["Nurse"],
      "WeeklyHoursLeft": 20,
      "PreferShiftForWork": ["Morning"],
      "NotAvailableOnDay": ["Sunday"],
      "NotAvailableOnDate": [{"Date": "2025-10-14", "Shift": "Evening"}],
      "PreferWith": [2],
      "ConflictWith": [3]
    },
    {
      "UserID": 2,
      "Name": "Bob",
      "Skills": ["Nurse"],
      "WeeklyHoursLeft": 18,
      "PreferShiftForWork": ["Evening"],
      "NotAvailableOnDay": ["Saturday"],
      "NotAvailableOnDate": [],
      "PreferWith": [1],
      "ConflictWith": []
    },
    {
      "UserID": 3,
      "Name": "Charlie",
      "Skills": ["Technician"],
      "WeeklyHoursLeft": 22,
      "PreferShiftForWork": ["Night"],
      "NotAvailableOnDay": [],
      "NotAvailableOnDate": [{"Date": "2025-10-15", "Shift": "Night"}],
      "PreferWith": [],
      "ConflictWith": [1]
    }
  ],

  "Routines": [
    {"Date": "2025-10-13", "Shift": "Morning", "Role": "Nurse"},
    {"Date": "2025-10-13", "Shift": "Evening", "Role": "Nurse"},
    {"Date": "2025-10-14", "Shift": "Night", "Role": "Technician"},
    {"Date": "2025-10-15", "Shift": "Morning", "Role": "Nurse"}
  ],

  "CompanyRules": {
    "MaxShiftsPerDay": 1,
    "MaxHoursPerWeek": 40,
    "MinRestHours": 8,
    "SoftWeights": {
      "preferred_shift": 10,
      "prefer_with": 6,
      "conflict_penalty": -8,
      "availability": 9
    }
  }
}
      


Example Output

      json
{
  "Status": "OPTIMAL",
  "Assignments": [
    {
      "Date": "2025-10-13",
      "Shift": "Morning",
      "Role": "Nurse",
      "AssignedUser": {"UserID": 1, "Name": "Alice", "Score": 95.0}
    },
    {
      "Date": "2025-10-13",
      "Shift": "Evening",
      "Role": "Nurse",
      "AssignedUser": {"UserID": 2, "Name": "Bob", "Score": 90.0}
    },
    {
      "Date": "2025-10-14",
      "Shift": "Night",
      "Role": "Technician",
      "AssignedUser": {"UserID": 3, "Name": "Charlie", "Score": 88.0}
    },
    {
      "Date": "2025-10-15",
      "Shift": "Morning",
      "Role": "Nurse",
      "AssignedUser": {"UserID": 1, "Name": "Alice", "Score": 92.0}
    }
  ]
}
      


Notes
  Works fully offline after installing dependencies
  Ideal for employee, nurse, or factory shift scheduling
  Easily extendable with new constraints or company policies
