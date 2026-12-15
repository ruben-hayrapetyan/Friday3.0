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

// The contact form notes when the page opened, so a message sent within seconds of it is taken for a bot's (H151).
(function () {
  document.querySelectorAll("[data-started]").forEach(function (field) { field.value = String(Date.now()); });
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
