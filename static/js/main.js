"use strict";

// Ask before destructive actions.
document.querySelectorAll("form[data-confirm]").forEach((form) => {
  form.addEventListener("submit", (event) => {
    if (!window.confirm(form.dataset.confirm)) event.preventDefault();
  });
});

// Stop double submission of the order form.
document.querySelectorAll("form[data-once]").forEach((form) => {
  form.addEventListener("submit", () => {
    form.querySelectorAll("button").forEach((button) => { button.disabled = true; });
  });
});
// Re-enable buttons if the page is restored with the Back button.
window.addEventListener("pageshow", () => {
  document.querySelectorAll("form[data-once] button").forEach((button) => { button.disabled = false; });
});

// "Confirm password" fields must match.
document.querySelectorAll("input[data-match]").forEach((confirmInput) => {
  const original = confirmInput.form.querySelector(`[name="${confirmInput.dataset.match}"]`);
  const check = () => {
    confirmInput.setCustomValidity(confirmInput.value === original.value ? "" : "Passwords do not match.");
  };
  confirmInput.addEventListener("input", check);
  original.addEventListener("input", check);
});
