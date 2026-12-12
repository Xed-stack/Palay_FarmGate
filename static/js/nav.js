/* Keeps the labelled side panel in sync with the section being viewed. */
(function () {
  var links = Array.prototype.slice.call(document.querySelectorAll(".rail nav a[data-nav]"));
  var sections = ["overview", "outlook", "forecast-chart", "calculator", "volatility", "seasonal"];
  var navLocked = false;        // keep the clicked section active until the user scrolls
  var lastFlash = { id: "", at: 0 };

  function setActive(name) {
    links.forEach(function (a) { a.classList.toggle("active", a.dataset.nav === name); });
  }

  function flash(id) {
    var el = document.getElementById(id);
    var now = Date.now();
    if (!el || (lastFlash.id === id && now - lastFlash.at < 700)) return;
    lastFlash = { id: id, at: now };
    el.classList.remove("section-highlight");
    void el.offsetWidth;                    // restart the CSS animation
    el.classList.add("section-highlight");
    setTimeout(function () { el.classList.remove("section-highlight"); }, 1300);
  }

  function navigate(id) {
    if (sections.indexOf(id) < 0) return;
    navLocked = true;                       // scroll-spy resumes on real user scroll
    setActive(id);
    flash(id);
  }

  ["wheel", "touchstart", "keydown"].forEach(function (event) {
    window.addEventListener(event, function () { navLocked = false; }, { passive: true });
  });

  if (document.body.getAttribute("data-page") === "dashboard") {
    var hash = (location.hash || "").replace("#", "") || "overview";
    navigate(hash);                         // arriving from Import highlights the target

    links.forEach(function (a) {
      a.addEventListener("click", function () { navigate(a.dataset.nav); });
    });
    window.addEventListener("hashchange", function () {
      navigate((location.hash || "").replace("#", ""));
    });

    if ("IntersectionObserver" in window) {
      var observer = new IntersectionObserver(function (entries) {
        if (navLocked) return;
        entries.forEach(function (entry) {
          if (entry.isIntersecting) setActive(entry.target.id);
        });
      }, { rootMargin: "-15% 0px -70% 0px" });
      sections.forEach(function (id) {
        var el = document.getElementById(id);
        if (el) observer.observe(el);
      });
    }
  }
})();
