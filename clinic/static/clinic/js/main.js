// Clinova small UI helpers
document.addEventListener('DOMContentLoaded', function () {
  // Loading state for buttons/forms
  document.querySelectorAll('form').forEach(function (form) {
    form.addEventListener('submit', function () {
      const btn = form.querySelector('button[type="submit"][data-loading-text]');
      if (btn && !btn.disabled) {
        btn.dataset.originalText = btn.innerHTML;
        btn.innerHTML = '<span class="spinner-border spinner-border-sm me-1" role="status" aria-hidden="true"></span>' + btn.dataset.loadingText;
        btn.disabled = true;
        // allow normal submit to continue
        setTimeout(function(){ btn.disabled = false; if(btn.dataset.originalText) btn.innerHTML = btn.dataset.originalText; }, 8000);
      }
    });
  });
});
