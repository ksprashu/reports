(function () {
  var root = document.documentElement;
  var key = "reports-theme";
  root.classList.add("js");

  try {
    var stored = localStorage.getItem(key);
    if (stored === "light" || stored === "dark") {
      root.setAttribute("data-theme", stored);
    }
  } catch (err) {
    /* Storage can be blocked. The page still follows the system theme. */
  }

  function mode() {
    var set = root.getAttribute("data-theme");
    if (set === "light" || set === "dark") return set;
    return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
  }

  document.addEventListener("DOMContentLoaded", function () {
    var button = document.getElementById("theme");
    if (button) {
      function paint() {
        var dark = mode() === "dark";
        button.setAttribute("aria-pressed", dark ? "true" : "false");
        button.textContent = dark ? "Light" : "Dark";
        button.setAttribute("aria-label", dark ? "Switch to light mode" : "Switch to dark mode");
      }

      // With no saved choice the page follows the system theme, so keep the
      // button's label in step when that changes. Leave data-theme unset.
      var system = window.matchMedia("(prefers-color-scheme: dark)");
      var follow = function () {
        paint();
      };
      if (system.addEventListener) {
        system.addEventListener("change", follow);
      } else if (system.addListener) {
        system.addListener(follow);
      }

      button.addEventListener("click", function () {
        var next = mode() === "dark" ? "light" : "dark";
        root.setAttribute("data-theme", next);
        try {
          localStorage.setItem(key, next);
        } catch (err) {
          /* The choice lasts for this view only. */
        }
        paint();
      });
      paint();
    }

    document.querySelectorAll("tr.entry").forEach(function (row) {
      var link = row.querySelector("a");
      if (!link) return;
      row.addEventListener("click", function (event) {
        if (event.button !== 0) return;
        if (event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
        if (event.target.closest("a")) return;
        window.location.href = link.href;
      });
    });
  });
})();
