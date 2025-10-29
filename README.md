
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
  "StartDate": "2025-01-01",
  "EndDate": "2025-01-30",
  "CompanyRules": {
    "MaxWeeklyHours": 50,
    "PublicHolidays": [
      "2025-01-10",
      "2025-01-20"
    ],
    "WeekendDays": [
      "Saturday",
      "Sunday"
    ]
  },
  "Routines": [
    {
      "RoutineDate": "2025-01-01",
      "Shift": "Morning",
      "RequiredRoles": [
        "Nurse",
        "Engineer"
      ]
    },
    {
      "RoutineDate": "2025-01-01",
      "Shift": "Evening",
      "RequiredRoles": [
        "Doctor",
        "Driver"
      ]
    },
    {
      "RoutineDate": "2025-01-01",
      "Shift": "Night",
      "RequiredRoles": [
        "Developer"
      ]
    },
    {
      "RoutineDate": "2025-01-02",
      "Shift": "Morning",
      "RequiredRoles": [
        "Nurse",
        "Engineer"
      ]
    },
    {
      "RoutineDate": "2025-01-02",
      "Shift": "Evening",
      "RequiredRoles": [
        "Doctor",
        "Driver"
      ]
    },
    {
      "RoutineDate": "2025-01-02",
      "Shift": "Night",
      "RequiredRoles": [
        "Developer"
      ]
    },
    {
      "RoutineDate": "2025-01-03",
      "Shift": "Morning",
      "RequiredRoles": [
        "Nurse",
        "Engineer"
      ]
    },
    {
      "RoutineDate": "2025-01-03",
      "Shift": "Evening",
      "RequiredRoles": [
        "Doctor",
        "Driver"
      ]
    },
    {
      "RoutineDate": "2025-01-03",
      "Shift": "Night",
      "RequiredRoles": [
        "Developer"
      ]
    }
  ],
  "Users": [
    {
      "UserID": 1,
      "Name": "Alice Brown",
      "Role": "Nurse",
      "PlannedHolidays": [
        "2025-01-10"
      ],
      "NotAvailableOnDay": "Sunday",
      "Contract": {
        "ContractType": "FullTime",
        "AllowedShifts": [
          "Morning",
          "Evening"
        ],
        "WorkingDays": "Monday to Saturday",
        "WeeklyHoursLimit": 40
      },
      "Wishes": {
        "PreferShiftForWork": [
          "Morning"
        ],
        "PreferWorkingWith": [
          2
        ],
        "PreferWorkingOnWeekendOrPublicHoliday": false,
        "PreferredOffDays": [
          "Sunday"
        ],
        "PreferNotAvailableOnDate": [],
        "Conflicts": []
      }
    },
    {
      "UserID": 2,
      "Name": "Bob Smith",
      "Role": "Engineer",
      "PlannedHolidays": [],
      "NotAvailableOnDay": "Saturday",
      "Contract": {
        "ContractType": "FullTime",
        "AllowedShifts": [
          "Morning",
          "Evening"
        ],
        "WorkingDays": "Monday to Friday",
        "WeeklyHoursLimit": 45
      },
      "Wishes": {
        "PreferShiftForWork": [
          "Morning"
        ],
        "PreferWorkingWith": [
          1
        ],
        "PreferWorkingOnWeekendOrPublicHoliday": true,
        "PreferredOffDays": [
          "Saturday"
        ],
        "PreferNotAvailableOnDate": [],
        "Conflicts": []
      }
    },
    {
      "UserID": 3,
      "Name": "Carol Johnson",
      "Role": "Doctor",
      "PlannedHolidays": [
        "2025-01-20"
      ],
      "NotAvailableOnDay": "Friday",
      "Contract": {
        "ContractType": "FullTime",
        "AllowedShifts": [
          "Evening",
          "Night"
        ],
        "WorkingDays": "Monday to Saturday",
        "WeeklyHoursLimit": 40
      },
      "Wishes": {
        "PreferShiftForWork": [
          "Evening"
        ],
        "PreferWorkingWith": [
          4
        ],
        "PreferWorkingOnWeekendOrPublicHoliday": true,
        "PreferredOffDays": [
          "Friday"
        ],
        "PreferNotAvailableOnDate": [],
        "Conflicts": []
      }
    },
    {
      "UserID": 4,
      "Name": "David Lee",
      "Role": "Driver",
      "PlannedHolidays": [],
      "NotAvailableOnDay": "Wednesday",
      "Contract": {
        "ContractType": "PartTime",
        "AllowedShifts": [
          "Evening"
        ],
        "WorkingDays": "Monday to Friday",
        "WeeklyHoursLimit": 24
      },
      "Wishes": {
        "PreferShiftForWork": [
          "Evening"
        ],
        "PreferWorkingWith": [
          3
        ],
        "PreferWorkingOnWeekendOrPublicHoliday": false,
        "PreferredOffDays": [
          "Wednesday"
        ],
        "PreferNotAvailableOnDate": [],
        "Conflicts": []
      }
    },
    {
      "UserID": 5,
      "Name": "Emma Wilson",
      "Role": "Developer",
      "PlannedHolidays": [],
      "NotAvailableOnDay": "Monday",
      "Contract": {
        "ContractType": "FullTime",
        "AllowedShifts": [
          "Night"
        ],
        "WorkingDays": "Tuesday to Sunday",
        "WeeklyHoursLimit": 40
      },
      "Wishes": {
        "PreferShiftForWork": [
          "Night"
        ],
        "PreferWorkingWith": [],
        "PreferWorkingOnWeekendOrPublicHoliday": true,
        "PreferredOffDays": [
          "Monday"
        ],
        "PreferNotAvailableOnDate": [],
        "Conflicts": []
      }
    }
  ]
}      


Example Output

      json
{
    "Status": "OPTIMAL",
    "Assignments": [
        {
            "Date": "2025-01-01",
            "Shift": "Morning",
            "Role": "Nurse",
            "AssignedUser": {
                "UserID": 1,
                "Name": "Alice Brown",
                "Score": 94.9
            }
        },
        {
            "Date": "2025-01-01",
            "Shift": "Morning",
            "Role": "Engineer",
            "AssignedUser": {
                "UserID": 2,
                "Name": "Bob Smith",
                "Score": 100.0
            }
        },
        {
            "Date": "2025-01-01",
            "Shift": "Evening",
            "Role": "Doctor",
            "AssignedUser": {
                "UserID": 3,
                "Name": "Carol Johnson",
                "Score": 94.9
            }
        },
        {
            "Date": "2025-01-01",
            "Shift": "Evening",
            "Role": "Driver",
            "AssignedUser": {
                "UserID": 4,
                "Name": "David Lee",
                "Score": 50.0
            }
        },
        {
            "Date": "2025-01-01",
            "Shift": "Night",
            "Role": "Developer",
            "AssignedUser": {
                "UserID": 5,
                "Name": "Emma Wilson",
                "Score": 94.9
            }
        },
        {
            "Date": "2025-01-02",
            "Shift": "Morning",
            "Role": "Nurse",
            "AssignedUser": {
                "UserID": 1,
                "Name": "Alice Brown",
                "Score": 94.9
            }
        },
        {
            "Date": "2025-01-02",
            "Shift": "Morning",
            "Role": "Engineer",
            "AssignedUser": {
                "UserID": 2,
                "Name": "Bob Smith",
                "Score": 100.0
            }
        },
        {
            "Date": "2025-01-02",
            "Shift": "Evening",
            "Role": "Doctor",
            "AssignedUser": {
                "UserID": 3,
                "Name": "Carol Johnson",
                "Score": 94.9
            }
        },
        {
            "Date": "2025-01-02",
            "Shift": "Evening",
            "Role": "Driver",
            "AssignedUser": {
                "UserID": 4,
                "Name": "David Lee",
                "Score": 74.7
            }
        },
        {
            "Date": "2025-01-02",
            "Shift": "Night",
            "Role": "Developer",
            "AssignedUser": {
                "UserID": 5,
                "Name": "Emma Wilson",
                "Score": 94.9
            }
        },
        {
            "Date": "2025-01-03",
            "Shift": "Morning",
            "Role": "Nurse",
            "AssignedUser": {
                "UserID": 1,
                "Name": "Alice Brown",
                "Score": 94.9
            }
        },
        {
            "Date": "2025-01-03",
            "Shift": "Morning",
            "Role": "Engineer",
            "AssignedUser": {
                "UserID": 2,
                "Name": "Bob Smith",
                "Score": 100.0
            }
        },
        {
            "Date": "2025-01-03",
            "Shift": "Evening",
            "Role": "Doctor",
            "AssignedUser": {
                "UserID": 3,
                "Name": "Carol Johnson",
                "Score": 50.0
            }
        },
        {
            "Date": "2025-01-03",
            "Shift": "Evening",
            "Role": "Driver",
            "AssignedUser": {
                "UserID": 4,
                "Name": "David Lee",
                "Score": 74.7
            }
        },
        {
            "Date": "2025-01-03",
            "Shift": "Night",
            "Role": "Developer",
            "AssignedUser": {
                "UserID": 5,
                "Name": "Emma Wilson",
                "Score": 94.9
            }
        }
    ]
}

Notes
  Works fully offline after installing dependencies
  Ideal for employee, nurse, or factory shift scheduling
  Easily extendable with new constraints or company policies
