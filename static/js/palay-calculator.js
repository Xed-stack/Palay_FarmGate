/* Three selectable forecast months feed the harvest-value calculator. */
(function () {
  const input = document.getElementById("palay-kg");
  if (!input) return;

  const months = Array.prototype.slice.call(document.querySelectorAll(".calc-month"));
  const priceEl = document.getElementById("calc-price");
  const rangeEl = document.getElementById("calc-range");
  const current = document.getElementById("calc-current");
  const lower = document.getElementById("calc-lower");
  const upper = document.getElementById("calc-upper");
  const swing = document.getElementById("calc-swing");
  const peso = value => "₱" + value.toLocaleString("en-PH", {minimumFractionDigits: 2, maximumFractionDigits: 2});

  let active = months.filter(b => b.classList.contains("active"))[0] || months[0];
  if (!active) return;

  function values() {
    return {price: Number(active.dataset.price),
            lower: Number(active.dataset.lower),
            upper: Number(active.dataset.upper)};
  }

  function showAssumptions() {
    const v = values();
    priceEl.textContent = peso(v.price) + " / kg";
    rangeEl.textContent = peso(v.lower) + " – " + peso(v.upper) + " / kg";
  }

  function calculate() {
    const kg = Number(input.value);
    if (!input.value || !Number.isFinite(kg) || kg <= 0) {
      current.textContent = peso(0); lower.textContent = peso(0);
      upper.textContent = peso(0); swing.textContent = "±" + peso(0); return;
    }
    const v = values();
    current.textContent = peso(kg * v.price);
    lower.textContent = peso(Math.max(0, kg * v.lower));
    upper.textContent = peso(kg * v.upper);
    swing.textContent = "±" + peso(kg * (v.upper - v.lower) / 2);
  }

  months.forEach(button => button.addEventListener("click", function () {
    months.forEach(b => b.classList.remove("active"));
    button.classList.add("active");
    active = button;
    showAssumptions();
    calculate();
  }));
  input.addEventListener("input", calculate);
  showAssumptions();
  calculate();
})();
