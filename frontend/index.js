// Fetch config.json and dynamically load libraries
fetch('/static/config.json')
  .then(response => response.json())
  .then(config => {
    // Load CSS
    config.css.forEach(href => {
      const link = document.createElement('link');
      link.rel = 'stylesheet';
      link.href = href;
      document.head.appendChild(link);
    });

    // Load JS
    const scriptPromises = config.js.map(src => {
      return new Promise(resolve => {
        const script = document.createElement('script');
        script.src = src;
        script.defer = true;
        script.onload = resolve;
        document.body.appendChild(script);
      });
    });

    Promise.all(scriptPromises).then(() => {
      console.log('✅ All external scripts loaded.');
      initializeApp();
    });
  })
  .catch(err => console.error('❌ Error loading config.json:', err));

function initializeApp() {
  console.log('🚀 Smart Planner initialized.');

  $(document).ready(function () {
    const apiUrl = "http://127.0.0.1:8000/GenerateShiftPlansfromcsv";
    const shiftOrder = { "Morning": 1, "Evening": 2, "Night": 3 };
    const HOURS_PER_SHIFT = 8;

    $("#resultsSection").hide();
    $("#placeholderMessage").show();

    // Custom sorting for shift column
    $.fn.dataTable.ext.order["shift-order"] = function (settings, col) {
      return this.api()
        .column(col, { order: "index" })
        .nodes()
        .map(td => shiftOrder[$(td).text()] || 99);
    };

    // File input tick
    $(".custom-file input[type='file']").on("change", function () {
      const fileName = this.files[0]?.name || "No file chosen";
      $(this).siblings(".custom-file-text").html(`
        <i class="fa fa-check-circle" style="color:white"></i> ${fileName}
      `);
    });

    // Form submission
    $("#uploadForm").on("submit", async function (e) {
      e.preventDefault();

      const rulesFile = $("#rulesFile")[0].files[0];
      const routinesFile = $("#routinesFile")[0].files[0];
      const usersFile = $("#usersFile")[0].files[0];

      if (!rulesFile || !routinesFile || !usersFile) {
        alert("Please upload all three CSV files first!");
        return;
      }

      const formData = new FormData();
      formData.append("company_rules", rulesFile);
      formData.append("routines", routinesFile);
      formData.append("users", usersFile);

      $("#parseBtn").prop("disabled", true).text("Processing...");

      try {
        const res = await fetch(apiUrl, { method: "POST", body: formData });
        if (!res.ok) throw new Error(await res.text());
        const data = await res.json();

        if (!data.Assignments) throw new Error("Invalid response from API.");

        // Main Assignments Table
        const tableData = data.Assignments.map(a => [
          a.Date,
          a.Shift,
          a.Role,
          a.AssignedUser ? a.AssignedUser.Name : "Unassigned",
          a.AssignedUser ? a.AssignedUser.Hours : "-"
        ]);

        initDataTable("#dataTable", tableData, [
          "Date", "Shift", "Role", "Assigned User", "Hours Worked"
        ], { shiftOrder: true });

        // User Summary Table with weekly limit enforcement
        const userMap = {};

        data.Assignments.forEach(a => {
          if (!a.AssignedUser) return;
          const name = a.AssignedUser.Name;
          const hours = a.AssignedUser.Hours || HOURS_PER_SHIFT;
          const weeklyLimit = a.AssignedUser.WeeklyHoursLimit || Infinity;

          if (!userMap[name]) {
            userMap[name] = {
              totalHours: 0,
              totalShifts: 0,
              assignments: [],
              weeklyHours: {},
              weeklyLimit: weeklyLimit
            };
          }

          // Week key based on ISO week
          const dt = new Date(a.Date);
          const weekKey = dt.getFullYear() + '-' + getWeekNumber(dt);

          userMap[name].weeklyHours[weekKey] = userMap[name].weeklyHours[weekKey] || 0;

          // Only add if it does not exceed weekly limit
          if (userMap[name].weeklyHours[weekKey] + hours <= weeklyLimit) {
            userMap[name].weeklyHours[weekKey] += hours;
            userMap[name].totalHours += hours;
            userMap[name].totalShifts++;
            userMap[name].assignments.push(a);
          }
        });

        const summaryData = Object.entries(userMap).map(([name, info]) => [
          name,
          info.totalShifts,
          info.totalHours,
          `<button class="viewDetailsBtn" data-user='${JSON.stringify(info.assignments)}'>View Details</button>`
        ]);

        initDataTable("#userSummaryTable", summaryData, [
          "User", "Total Shifts", "Total Hours", "Details"
        ]);

        $("#assignmentsHeading").show();
        $("#userSummaryHeading").show();
        $("#parseBtn").prop("disabled", false).text("Generate Schedule");

      } catch (err) {
        console.error(err);
        alert("Error processing files: " + err.message);
        $("#parseBtn").prop("disabled", false).text("Generate Schedule");
      }
    });

    // Details Modal
    $(document).on("click", ".viewDetailsBtn", function () {
      const tr = $(this).closest("tr");
      const table = $("#userSummaryTable").DataTable();
      const row = table.row(tr);

      if (row.child.isShown()) {
        row.child.hide();
        tr.removeClass("shown");
      } else {
        const assignments = JSON.parse($(this).attr("data-user"));
        const shiftHoursMap = { Morning: 8, Evening: 8, Night: 8 };
        const weeklyLimit = assignments[0]?.AssignedUser?.WeeklyHoursLimit || Infinity;
        const weeklyHours = {};
        let totalHours = 0;

        const detailsHtml = `
          <div class="child-row-container">
            <table>
              <thead>
                <tr>
                  <th>Date</th>
                  <th>Day</th>
                  <th>Shift</th>
                  <th>Hours Worked</th>
                </tr>
              </thead>
              <tbody>
                ${assignments.map(a => {
                  const dt = new Date(a.Date);
                  const weekKey = dt.getFullYear() + '-' + getWeekNumber(dt);
                  weeklyHours[weekKey] = weeklyHours[weekKey] || 0;
                  let hours = shiftHoursMap[a.Shift] || 0;

                  if (weeklyHours[weekKey] + hours > weeklyLimit) {
                    hours = 0;
                  } else {
                    weeklyHours[weekKey] += hours;
                    totalHours += hours;
                  }

                  const day = dt.toLocaleDateString("en-US", { weekday: "long" });
                  return `<tr>
                    <td>${a.Date}</td>
                    <td>${day}</td>
                    <td>${a.Shift}</td>
                    <td>${hours}</td>
                  </tr>`;
                }).join('')}
                <tr style="font-weight:bold">
                  <td colspan="3">Total Hours</td>
                  <td>${totalHours}</td>
                </tr>
              </tbody>
            </table>
          </div>
        `;
        row.child(detailsHtml).show();
        tr.addClass("shown");
      }
    });

    // Get ISO week number
    function getWeekNumber(dt) {
      const onejan = new Date(dt.getFullYear(),0,1);
      const dayOfYear = ((dt - onejan + 86400000)/86400000);
      return Math.ceil((dayOfYear + onejan.getDay() + 1)/7);
    }

    function initDataTable(selector, data, columns, opts = {}) {
      if ($.fn.dataTable.isDataTable(selector)) {
        $(selector).DataTable().destroy();
        $(selector).empty();
      }

      $(selector).DataTable({
        data: data,
        columns: columns.map(title => ({ title })),
        responsive: true,
        scrollY: "400px",
        scrollCollapse: true,
        paging: true,
        info: false,
        order: opts.shiftOrder ? [[0, "asc"], [1, "asc"]] : [],
        columnDefs: opts.shiftOrder
          ? [{ targets: 1, orderDataType: "shift-order" }]
          : [],
        dom: '<"top-wrapper"l f>rt<"bottom-wrapper"p>',
        initComplete: function () {
          $(`${selector}_filter input`).attr("placeholder", "Search...").addClass("custom-search");
        }
      });
    }

    $(".close-modal").on("click", () => $("#detailsModal").hide());
    $(window).on("click", e => {
      if ($(e.target).is("#detailsModal")) $("#detailsModal").hide();
    });
  });
}
