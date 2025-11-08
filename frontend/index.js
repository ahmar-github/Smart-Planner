// $(document).ready(function() {
//   const shiftOrder = { "Morning": 1, "Evening": 2, "Night": 3 };

//   $.fn.dataTable.ext.order['shift-order'] = function(settings, col) {
//     return this.api().column(col, { order: 'index' }).nodes().map(td => shiftOrder[$(td).text()] || 99);
//   };

//   // Show selected file names
//   $('.custom-file input[type="file"]').on('change', function() {
//     const fileName = this.files[0]?.name || "No file chosen";
//     $(this).siblings('.custom-file-text').text(fileName);
//   });

//   $('#parseBtn').click(async function() {
//     const rulesFile = $('#rulesFile')[0].files[0];
//     const routinesFile = $('#routinesFile')[0].files[0];
//     const usersFile = $('#usersFile')[0].files[0];

//     if (!rulesFile || !routinesFile || !usersFile) {
//       alert("Please upload all three CSV files first!");
//       return;
//     }

//     const formData = new FormData();
//     formData.append('company_rules', rulesFile);
//     formData.append('routines', routinesFile);
//     formData.append('users', usersFile);

//     $('#parseBtn').prop('disabled', true).text('Processing...');

//     try {
//       const response = await fetch("http://127.0.0.1:8000/GenerateShiftPlansfromcsv", {
//         method: 'POST',
//         body: formData
//       });

//       if (!response.ok) throw new Error(await response.text());
//       const jsonData = await response.json();

//       const tableData = jsonData.Assignments.map(a => [
//         a.Date,
//         a.Shift,
//         a.Role,
//         a.AssignedUser?.Name || "Unassigned",
//         a.AssignedUser?.Hours || "-"
//       ]);

//       if ($.fn.dataTable.isDataTable('#dataTable')) {
//         $('#dataTable').DataTable().destroy();
//         $('#dataTable').empty();
//       }

//       $('#dataTable').DataTable({
//         data: tableData,
//         columns: [
//           { title: "Date" },
//           { title: "Shift" },
//           { title: "Role" },
//           { title: "Assigned User" },
//           { title: "Hours Worked" }
//         ],
//         responsive: true,
//         scrollY: "400px",
//         scrollCollapse: true,
//         paging: true,                // enable paging
//         pageLength: 5,               // default rows
//         lengthMenu: [[5,10,20,-1],[5,10,20,"All"]],
//         info: false,
//         order: [[0,'asc'], [1,'asc']],
//         columnDefs: [{ targets: 1, orderDataType: 'shift-order' }],
//         dom: 'lfrt',                 // length + filter + table
//         initComplete: function() {
//           $('#dataTable_filter input')
//             .addClass('custom-search')
//             .attr('placeholder','Search Smart Planner...');
//         }
//       });

//     } catch (error) {
//       console.error(error);
//       alert("Error: " + error.message);
//     } finally {
//       $('#parseBtn').prop('disabled', false).text('Parse & Show Table');
//     }
//   });
// });

$(document).ready(function() {
  const shiftOrder = { "Morning": 1, "Evening": 2, "Night": 3 };

  $.fn.dataTable.ext.order['shift-order'] = function(settings, col) {
    return this.api().column(col, { order: 'index' }).nodes().map(td => shiftOrder[$(td).text()] || 99);
  };

  // Use this endpoint only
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

    } catch (error) {
      console.error(error);
      alert("Error: " + error.message);
    } finally {
      $('#parseBtn').prop('disabled', false).text('Parse & Show Table');
    }
  });
});
