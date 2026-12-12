/* Floating "please wait" indicator shown while the PSA CSV is being imported. */
(function () {
  var form = document.querySelector("form.import-form");
  var overlay = document.getElementById("import-loader");
  var label = document.getElementById("import-loader-text");
  if (!form || !overlay || !label) return;

  var submitting = false;
  form.addEventListener("submit", function (event) {
    if (submitting) return;
    if (!form.reportValidity()) return;    // keep native "file required" validation
    event.preventDefault();
    submitting = true;

    var input = form.querySelector("input[type=file]");
    var name = input && input.files && input.files[0] ? input.files[0].name : "file";
    label.textContent = "Importing " + name + " Please Wait.";
    overlay.hidden = false;
    setTimeout(function () { form.submit(); }, 60);   // let the browser paint first
  });
})();
