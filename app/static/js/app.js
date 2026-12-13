/* CampusConnect Client Enhancements */

document.addEventListener("DOMContentLoaded", () => {
  // Confirmation dialogs for destructive or state-changing forms
  document.querySelectorAll("form[data-confirm]").forEach((form) => {
    form.addEventListener("submit", (event) => {
      const message = form.getAttribute("data-confirm");
      if (message && !window.confirm(message)) {
        event.preventDefault();
      }
    });
  });

  // Prevent double submissions on standard action forms
  document.querySelectorAll("form[data-loading-submit]").forEach((form) => {
    form.addEventListener("submit", (event) => {
      if (event.defaultPrevented) {
        return;
      }
      const btn = form.querySelector("button[type='submit'], input[type='submit']");
      if (btn) {
        btn.disabled = true;
        if (btn.tagName === "BUTTON") {
          btn.dataset.originalText = btn.innerHTML;
          btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1" role="status" aria-hidden="true"></span>Processing...';
        }
      }
    });
  });

  // Select-all checkbox for bulk attendee attendance actions
  const selectAllCheckbox = document.getElementById("select-all-attendees");
  if (selectAllCheckbox) {
    selectAllCheckbox.addEventListener("change", () => {
      document.querySelectorAll(".attendee-checkbox").forEach((box) => {
        box.checked = selectAllCheckbox.checked;
      });
    });
  }

  // Optional camera QR scanner on Admin Check-In Desk
  const scannerBtn = document.getElementById("start-qr-scanner-btn");
  if (scannerBtn && typeof Html5Qrcode !== "undefined") {
    scannerBtn.addEventListener("click", () => {
      scannerBtn.disabled = true;
      const qrScanner = new Html5Qrcode("qr-reader");
      qrScanner
        .start(
          { facingMode: "environment" },
          { fps: 10, qrbox: 220 },
          (decodedText) => {
            const input = document.getElementById("checkin-token-input");
            const form = document.getElementById("checkin-token-form");
            if (input && form) {
              input.value = decodedText.trim();
              qrScanner.stop().finally(() => form.submit());
            }
          },
          () => {}
        )
        .catch(() => {
          scannerBtn.disabled = false;
        });
    });
  }

  // Initialize Admin Dashboard Charts if Chart.js and data blocks are present
  if (typeof Chart !== "undefined") {
    initAdminCharts();
  }
});

function readJsonBlock(elementId) {
  const el = document.getElementById(elementId);
  if (!el) return null;
  try {
    return JSON.parse(el.textContent);
  } catch (_err) {
    return null;
  }
}

function initAdminCharts() {
  const categoryData = readJsonBlock("chart-category-data");
  const categoryCanvas = document.getElementById("categoryRegistrationsChart");
  if (categoryCanvas && categoryData && categoryData.labels.length > 0) {
    new Chart(categoryCanvas, {
      type: "bar",
      data: {
        labels: categoryData.labels,
        datasets: [
          {
            label: "Active Registrations",
            data: categoryData.counts,
            backgroundColor: "#2563eb",
            borderRadius: 6,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: { display: false },
        },
        scales: {
          y: {
            beginAtZero: true,
            ticks: { precision: 0 },
          },
        },
      },
    });
  }

  const attendanceData = readJsonBlock("chart-attendance-data");
  const attendanceCanvas = document.getElementById("attendanceBreakdownChart");
  if (attendanceCanvas && attendanceData) {
    const total = attendanceData.counts.reduce((acc, v) => acc + v, 0);
    if (total > 0) {
      new Chart(attendanceCanvas, {
        type: "doughnut",
        data: {
          labels: attendanceData.labels,
          datasets: [
            {
              data: attendanceData.counts,
              backgroundColor: ["#059669", "#dc2626", "#94a3b8"],
              borderWidth: 2,
              borderColor: "#ffffff",
            },
          ],
        },
        options: {
          responsive: true,
          maintainAspectRatio: false,
          cutout: "65%",
          plugins: {
            legend: {
              position: "bottom",
            },
          },
        },
      });
    }
  }

  const capacityData = readJsonBlock("chart-capacity-data");
  const capacityCanvas = document.getElementById("eventCapacityChart");
  if (capacityCanvas && capacityData && capacityData.labels.length > 0) {
    new Chart(capacityCanvas, {
      type: "bar",
      data: {
        labels: capacityData.labels,
        datasets: [
          {
            label: "Registered",
            data: capacityData.registered,
            backgroundColor: "#0f2537",
            borderRadius: 4,
          },
          {
            label: "Available Spaces",
            data: capacityData.remaining,
            backgroundColor: "#cbd5e1",
            borderRadius: 4,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        scales: {
          x: { stacked: true },
          y: {
            stacked: true,
            beginAtZero: true,
            ticks: { precision: 0 },
          },
        },
      },
    });
  }
}
