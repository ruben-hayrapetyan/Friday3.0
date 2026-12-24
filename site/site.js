// Sections arrive as you reach them: a short rise and fade, once. Nothing moves with reduced motion,
// and without scripts everything simply shows (only a page that runs scripts hides them first: `.js`).
(function () {
  var parts = document.querySelectorAll(".reveal");
  if (!("IntersectionObserver" in window) || window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    parts.forEach(function (el) { el.classList.add("in"); });
    return;
  }
  var seen = new IntersectionObserver(function (entries) {
    entries.forEach(function (entry) {
      if (entry.isIntersecting) { entry.target.classList.add("in"); seen.unobserve(entry.target); }
    });
  }, { rootMargin: "0px 0px -10% 0px" });
  parts.forEach(function (el) { seen.observe(el); });
})();

// Copy puts the Terminal line on the clipboard and says so for a moment.
(function () {
  document.querySelectorAll("[data-copy]").forEach(function (button) {
    button.addEventListener("click", function () {
      var line = button.parentNode.querySelector("code").textContent;
      var done = function () {
        button.textContent = "Copied";
        setTimeout(function () { button.textContent = "Copy"; }, 1600);
      };
      if (navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(line).then(done);
      else {
        var range = document.createRange();
        range.selectNodeContents(button.parentNode.querySelector("code"));
        getSelection().removeAllRanges();
        getSelection().addRange(range);
      }
    });
  });
})();

// The contact form sends how long the page was open, so a message sent within seconds is taken for a bot's (H151):
// counted here, as no clock is asked (23 Dec, the audit: it sent when the page opened by the visitor's clock, and one
// ahead of the site's lost the message). What's written stays in this tab until it's sent, so "Not sent yet" leads back
// to a form with the message still in it, and with the time already spent on it (24 Dec, the audit: Send pressed at once
// there was a bot's again, and the message was dropped).
(function () {
  var KEPT = "contact", FIELDS = ["email", "name", "kind", "message"];
  var form = document.querySelector("form.contact");
  var stored = function (act) { try { return act(sessionStorage); } catch (refused) { return null; } }; // some browsers refuse
  if (document.querySelector("[data-contact-sent]")) stored(function (s) { s.removeItem(KEPT); });
  if (!form) return;
  var kept = stored(function (s) { return JSON.parse(s.getItem(KEPT)); });
  if (kept) FIELDS.forEach(function (name) { if (kept[name]) form.elements[name].value = kept[name]; });
  form.addEventListener("submit", function () {
    var written = { spent: ((kept && kept.spent) || 0) + Math.round(performance.now()) };
    form.querySelector("[data-spent]").value = String(written.spent);
    FIELDS.forEach(function (name) { written[name] = form.elements[name].value; });
    stored(function (s) { s.setItem(KEPT, JSON.stringify(written)); });
  });
})();

// The Features page's recordings play while they're in view and pause when they leave it, so only the ones being looked
// at run (and load: preload is none). With reduced motion they stay on their still, with controls to play by hand.
(function () {
  var clips = document.querySelectorAll("video[data-loop]");
  if (!clips.length) return;
  if (!("IntersectionObserver" in window) || window.matchMedia("(prefers-reduced-motion: reduce)").matches) {
    clips.forEach(function (clip) { clip.controls = true; });
    return;
  }
  var seen = new IntersectionObserver(function (entries) {
    entries.forEach(function (entry) {
      var clip = entry.target;
      if (entry.isIntersecting) { var playing = clip.play(); if (playing && playing.catch) playing.catch(function () {}); }
      else clip.pause();
    });
  }, { threshold: 0.4 });
  clips.forEach(function (clip) { seen.observe(clip); });
})();
