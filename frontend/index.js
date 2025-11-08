$(document).ready(function() {
  const shiftOrder = { "Morning": 1, "Evening": 2, "Night": 3 };

  $.fn.dataTable.ext.order['shift-order'] = function(settings, col) {
    return this.api().column(col, { order: 'index' }).nodes().map(td => shiftOrder[$(td).text()] || 99);
  };

  const apiUrl = "http://127.0.0.1:8000/GenerateShiftPlansfromcsv";

  $('#parseBtn').click(async function() {
    const rulesFile = $('#rulesFile')[0].files[0];
    const routinesFile = $('#routinesFile')[0].files[0];
    const usersFile = $('#usersFile')[0].files[0];

    if (!rulesFile || !routinesFile || !usersFile) {
      alert("Please upload all three CSV files first!");
      return;
    }

    const formData = new FormData();
    formData.append('company_rules', rulesFile);
    formData.append('routines', routinesFile);
    formData.append('users', usersFile);

    $('#parseBtn').prop('disabled', true).text('Processing...');

    try {
      const response = await fetch(apiUrl, {
        method: 'POST',
        body: formData
      });

      if (!response.ok) {
        const err = await response.text();
        throw new Error(`Server error: ${err}`);
      }

      const jsonData = await response.json();

      if (!jsonData.Assignments || !Array.isArray(jsonData.Assignments)) {
        alert("Invalid response format from backend");
        console.error(jsonData);
        return;
      }

      // ---------------- Main Table ----------------
      const tableData = jsonData.Assignments.map(a => [
        a.Date,
        a.Shift,
        a.Role,
        a.AssignedUser ? a.AssignedUser.Name : "Unassigned",
        a.AssignedUser ? a.AssignedUser.Hours : "-"
      ]);

      if ($.fn.dataTable.isDataTable('#dataTable')) {
        $('#dataTable').DataTable().destroy();
        $('#dataTable').empty();
      }

      $('#dataTable').DataTable({
        data: tableData,
        columns: [
          { title: "Date" },
          { title: "Shift" },
          { title: "Role" },
          { title: "Assigned User" },
          { title: "Hours Worked" }
        ],
        responsive: true,
        scrollY: "400px",
        scrollCollapse: true,
        paging: false,
        info: false,
        order: [[0, 'asc'], [1, 'asc']],
        columnDefs: [{ targets: 1, orderDataType: 'shift-order' }],
        dom: 'flrt',
        initComplete: function() {
          $('#dataTable_filter input')
            .addClass('custom-search')
            .attr('placeholder', 'Search Smart Planner...');
        }
      });

      // ---------------- User Summary ----------------
      // Aggregate hours per user
      const userMap = {};
      jsonData.Assignments.forEach(a => {
        if (a.AssignedUser) {
          const name = a.AssignedUser.Name;
          if (!userMap[name]) userMap[name] = { totalHours: 0, totalShifts: 0, assignments: [] };
          userMap[name].totalHours += a.AssignedUser.Hours || 0;
          userMap[name].totalShifts += 1;
          userMap[name].assignments.push(a);
        }
      });

      const summaryData = Object.entries(userMap).map(([name, info]) => [
        name,
        info.totalShifts,
        info.totalHours,
        `<button class="viewDetailsBtn" data-user='${JSON.stringify(info.assignments)}'>View Details</button>`
      ]);

      if ($.fn.dataTable.isDataTable('#userSummaryTable')) {
        $('#userSummaryTable').DataTable().destroy();
        $('#userSummaryTable').empty();
      }

      $('#userSummaryTable').DataTable({
        data: summaryData,
        columns: [
          { title: "User" },
          { title: "Total Shifts" },
          { title: "Total Hours" },
          { title: "Details" }
        ],
        responsive: true,
        scrollY: "300px",
        scrollCollapse: true,
        paging: false,
        info: false,
        dom: 'flrt'
      });

      // ---------------- User Details Table ----------------
      $(document).on('click', '.viewDetailsBtn', function() {
        const assignments = JSON.parse($(this).attr('data-user'));
        const detailsData = assignments.map(a => {
          const day = new Date(a.Date).toLocaleDateString('en-US', { weekday: 'long' });
          return [
            a.Date,
            day,
            a.Shift,
            a.AssignedUser ? a.AssignedUser.Hours : "-"
          ];
        });

        if ($.fn.dataTable.isDataTable('#userDetailsTable')) {
          $('#userDetailsTable').DataTable().destroy();
          $('#userDetailsTable').empty();
        }

        $('#userDetailsTable').DataTable({
          data: detailsData,
          columns: [
            { title: "Date" },
            { title: "Day" },
            { title: "Shift" },
            { title: "Hours Worked" }
          ],
          responsive: true,
          scrollY: "300px",
          scrollCollapse: true,
          paging: false,
          info: false,
          dom: 'flrt'
        });
      });

    } catch (error) {
      console.error(error);
      alert("Error: " + error.message);
    } finally {
      $('#parseBtn').prop('disabled', false).text('Parse & Show Table');
    }
  });
});
