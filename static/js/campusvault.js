document.addEventListener("DOMContentLoaded", () => {
  // Prevent accidental double-click submissions on idempotent financial forms
  document.querySelectorAll("form[data-idempotent-form]").forEach((form) => {
    form.addEventListener("submit", () => {
      const btn = form.querySelector('button[type="submit"]');
      if (btn && !btn.disabled) {
        btn.dataset.originalText = btn.innerHTML;
        btn.disabled = true;
        btn.innerHTML =
          '<span class="spinner-border spinner-border-sm me-2" role="status"></span>Processing...';
      }
    });
  });

  // Live availability & escrow deposit preview on Item Detail page
  const bookingPanel = document.getElementById("booking-calculator");
  if (bookingPanel) {
    const apiUrl = bookingPanel.dataset.apiUrl;
    const startInput = document.getElementById("id_start_date");
    const endInput = document.getElementById("id_end_date");
    const previewBox = document.getElementById("booking-preview-box");
    const submitBtn = document.getElementById("booking-submit-btn");

    async function refreshQuote() {
      const start = startInput?.value;
      const end = endInput?.value;
      if (!start || !end) {
        previewBox.innerHTML =
          '<p class="text-muted small mb-0">Select pickup and return dates to preview rental cost, refundable deposit, and real-time availability.</p>';
        return;
      }

      try {
        const res = await fetch(
          `${apiUrl}?start=${encodeURIComponent(start)}&end=${encodeURIComponent(end)}`
        );
        const data = await res.json();
        if (!data.valid) {
          previewBox.innerHTML = `<div class="alert alert-warning py-2 mb-0 small">${data.error}</div>`;
          if (submitBtn) submitBtn.disabled = true;
          return;
        }

        const badge = data.available
          ? '<span class="badge bg-success-subtle text-success border border-success-subtle">Dates Available</span>'
          : '<span class="badge bg-danger-subtle text-danger border border-danger-subtle">Dates Already Booked</span>';

        previewBox.innerHTML = `
          <div class="d-flex justify-content-between align-items-center mb-2">
            <span class="fw-semibold small">Escrow Breakdown (${data.days} day${data.days > 1 ? "s" : ""})</span>
            ${badge}
          </div>
          <div class="d-flex justify-content-between small text-muted">
            <span>Rental Fee</span>
            <span>₹${data.rental_amount}</span>
          </div>
          <div class="d-flex justify-content-between small text-muted">
            <span>Refundable Security Deposit</span>
            <span>₹${data.deposit_amount}</span>
          </div>
          <div class="d-flex justify-content-between small text-muted">
            <span>Included Platform Fee (5% from owner payout)</span>
            <span>₹${data.platform_fee}</span>
          </div>
          <hr class="my-2">
          <div class="d-flex justify-content-between fw-bold">
            <span>Total Locked in Escrow</span>
            <span class="text-primary">₹${data.total_hold}</span>
          </div>
        `;
        if (submitBtn) {
          submitBtn.disabled = !data.available;
        }
      } catch (err) {
        previewBox.innerHTML =
          '<div class="text-danger small">Could not verify date availability right now.</div>';
      }
    }

    startInput?.addEventListener("change", refreshQuote);
    endInput?.addEventListener("change", refreshQuote);
  }
});
