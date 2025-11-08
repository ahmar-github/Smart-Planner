$(document).ready(function() {
  const shiftOrder = { "Morning": 1, "Evening": 2, "Night": 3 };

  $.fn.dataTable.ext.order['shift-order'] = function(settings, col) {
    return this.api().column(col, { order: 'index' }).nodes().map(td => shiftOrder[$(td).text()] || 99);
  };

  const jsonData = {
    "Status": "OPTIMAL",
    "Assignments": [
        {"Date": "2025-01-01", "Shift": "Morning", "Role": "Nurse", "AssignedUser": {"UserID": 1, "Name": "Alice Brown", "Hours": 24}},
        {"Date": "2025-01-01", "Shift": "Morning", "Role": "Engineer", "AssignedUser": {"UserID": 2, "Name": "Bob Smith", "Hours": 24}},
        {"Date": "2025-01-01", "Shift": "Evening", "Role": "Doctor", "AssignedUser": {"UserID": 3, "Name": "Carol Johnson", "Hours": 24}},
        {"Date": "2025-01-01", "Shift": "Evening", "Role": "Driver", "AssignedUser": {"UserID": 4, "Name": "David Lee", "Hours": 24}},
        {"Date": "2025-01-01", "Shift": "Night", "Role": "Developer", "AssignedUser": {"UserID": 5, "Name": "Emma Wilson", "Hours": 24}},
        {"Date": "2025-01-02", "Shift": "Morning", "Role": "Nurse", "AssignedUser": {"UserID": 1, "Name": "Alice Brown", "Hours": 24}},
        {"Date": "2025-01-02", "Shift": "Morning", "Role": "Engineer", "AssignedUser": {"UserID": 2, "Name": "Bob Smith", "Hours": 24}},
        {"Date": "2025-01-02", "Shift": "Evening", "Role": "Doctor", "AssignedUser": {"UserID": 3, "Name": "Carol Johnson", "Hours": 24}},
        {"Date": "2025-01-02", "Shift": "Evening", "Role": "Driver", "AssignedUser": {"UserID": 4, "Name": "David Lee", "Hours": 24}},
        {"Date": "2025-01-02", "Shift": "Night", "Role": "Developer", "AssignedUser": {"UserID": 5, "Name": "Emma Wilson", "Hours": 24}},
        {"Date": "2025-01-03", "Shift": "Morning", "Role": "Nurse", "AssignedUser": {"UserID": 1, "Name": "Alice Brown", "Hours": 24}},
        {"Date": "2025-01-03", "Shift": "Morning", "Role": "Engineer", "AssignedUser": {"UserID": 2, "Name": "Bob Smith", "Hours": 24}},
        {"Date": "2025-01-03", "Shift": "Evening", "Role": "Doctor", "AssignedUser": {"UserID": 3, "Name": "Carol Johnson", "Hours": 24}},
        {"Date": "2025-01-03", "Shift": "Evening", "Role": "Driver", "AssignedUser": {"UserID": 4, "Name": "David Lee", "Hours": 24}},
        {"Date": "2025-01-03", "Shift": "Night", "Role": "Developer", "AssignedUser": {"UserID": 5, "Name": "Emma Wilson", "Hours": 24}}
    ]
  };

  const tableData = jsonData.Assignments.map(a => [a.Date, a.Shift, a.Role, a.AssignedUser.Name]);

  $('#dataTable').DataTable({
    data: tableData,
    columns: [
      { title: "Date" },
      { title: "Shift" },
      { title: "Role" },
      { title: "Name" }
    ],
    responsive: true,
    scrollY: "400px",
    scrollCollapse: true,
    paging: false, // pagination removed
    info: false, // info removed
    order: [[0, 'asc'], [1, 'asc']],
    columnDefs: [{ targets: 1, orderDataType: 'shift-order' }],
    dom: 'flrt', // show only filter + length (list) + table
    initComplete: function() {
      $('#dataTable_filter input')
        .addClass('custom-search')
        .attr('placeholder', 'Search Smart Planner...');
    }
  });
});
