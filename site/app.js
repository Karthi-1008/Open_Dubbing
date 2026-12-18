/* Open Dubbing site: the "what gets filled" demo, copy buttons and scroll reveals. No dependencies. */
(function () {
  "use strict";

  // ---------------------------------------------------------------- demo
  var film = [
    { len: 10, toggle: "p-intro" },
    { len: 35 },
    { len: 8, toggle: "p-cut" },
    { len: 37 },
    { len: 10, toggle: "p-credits" }
  ];
  var barDub = document.getElementById("bar-dub");
  var barOut = document.getElementById("bar-out");
  var outText = document.getElementById("p-out");
  var dubNote = document.getElementById("dub-note");

  function build(bar) {
    return film.map(function (s) {
      var d = document.createElement("div");
      d.className = "seg";
      d.style.flexGrow = s.len;
      bar.appendChild(d);
      return d;
    });
  }

  if (barDub && barOut && outText) {
    var dubSegs = build(barDub);
    var outSegs = build(barOut);
    var boxes = film.map(function (s) { return s.toggle ? document.getElementById(s.toggle) : null; });

    var render = function () {
      var missing = film.map(function (s, i) { return !!(boxes[i] && boxes[i].checked); });
      var total = film.reduce(function (a, s) { return a + s.len; }, 0);
      var dubLen = 0, runs = 0, prev = false;
      film.forEach(function (s, i) {
        var gone = missing[i];
        dubSegs[i].className = "seg " + (gone ? "gone" : "dub");
        dubSegs[i].textContent = gone ? "missing" : "dub";
        outSegs[i].className = "seg " + (gone ? "orig" : "dub");
        outSegs[i].textContent = gone ? "original" : "dub";
        if (!gone) dubLen += s.len;
        if (gone && !prev) runs++;
        prev = gone;
      });
      var pct = Math.round((dubLen / total) * 100);
      dubNote.textContent = runs ? runs + (runs === 1 ? " part missing" : " parts missing") : "complete";
      outText.innerHTML = runs
        ? "The result is the <b>full film</b>. The dub's audio covers <b>" + pct + "%</b> of it, and <b>" +
          runs + (runs === 1 ? " part" : " parts") + "</b> keep the original audio."
        : "Nothing is missing, so the result is the <b>whole film in the dub's audio</b>.";
    };

    boxes.forEach(function (b) { if (b) b.addEventListener("change", render); });
    render();
  }

  // ---------------------------------------------------------------- copy buttons
  document.querySelectorAll("[data-copy]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var text = btn.getAttribute("data-copy");
      var done = function () {
        var old = btn.textContent;
        btn.textContent = "Copied";
        setTimeout(function () { btn.textContent = old; }, 1600);
      };
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(done, function () {});
      } else {
        var ta = document.createElement("textarea");
        ta.value = text;
        ta.setAttribute("readonly", "");
        ta.style.position = "fixed";
        ta.style.opacity = "0";
        document.body.appendChild(ta);
        ta.select();
        try { document.execCommand("copy"); done(); } catch (e) { /* nothing to do */ }
        document.body.removeChild(ta);
      }
    });
  });

  // ---------------------------------------------------------------- reveal on scroll
  var items = document.querySelectorAll(".reveal");
  if ("IntersectionObserver" in window) {
    var io = new IntersectionObserver(function (entries) {
      entries.forEach(function (e) {
        if (e.isIntersecting) { e.target.classList.add("in"); io.unobserve(e.target); }
      });
    }, { threshold: 0.12 });
    items.forEach(function (el) { io.observe(el); });
  } else {
    items.forEach(function (el) { el.classList.add("in"); });
  }
})();
