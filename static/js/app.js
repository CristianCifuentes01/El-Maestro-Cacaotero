// Utilidades de interfaz para El Maestro Cacaotero
document.addEventListener("DOMContentLoaded", function () {
  // Prevenir envío duplicado accidental mientras se procesa un formulario y conservar idempotencia en servidor
  const forms = document.querySelectorAll("form[data-prevent-double-submit='true']");
  forms.forEach(function (form) {
    form.addEventListener("submit", function () {
      const btn = form.querySelector("button[type='submit']");
      if (btn && !btn.dataset.submitted) {
        btn.dataset.submitted = "true";
        btn.classList.add("opacity-80");
      }
    });
  });
});
