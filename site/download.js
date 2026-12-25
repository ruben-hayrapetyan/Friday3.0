// The download buttons name the visitor's computer: Friday is for Mac (H110) and, once a version has it (22 Dec:
// `data-linux` on this script, build_pages.py), Linux; elsewhere they say so instead of downloading something that
// won't open there. On Linux they lead to its .deb, .rpm and line for the terminal (/#linux). On a Mac Friday runs on
// Apple silicon only: Chrome and Edge can tell an Intel Mac, which is told so (H188); Safari and Firefox can't, and
// there the specs line under each button ("Apple silicon, macOS 14 or later") is the only warning.
(function () {
  var platform = ((navigator.userAgentData && navigator.userAgentData.platform) || navigator.platform || "").toLowerCase();
  var agent = navigator.userAgent.toLowerCase();
  var phone = /iphone|ipad|android/.test(agent) || (platform === "macintel" && navigator.maxTouchPoints > 1);
  var iphone = /iphone/.test(agent);  // Friday for iPhone is for it: it works with Friday on a Mac
  var mac = !phone && platform.indexOf("mac") === 0;
  var here = (navigator.platform || "").toLowerCase() + " " + agent;  // the chip: userAgentData's platform hasn't it
  var linux = !phone && /linux/.test(platform + here) && !/ cros /.test(agent);
  var linuxIsOut = !!(document.currentScript && document.currentScript.hasAttribute("data-linux"));
  var first = document.querySelector("[data-download]");
  var file = first ? first.getAttribute("href") : "/#get";  // the current disk image, as the page names it

  function cannot(label, note, anyway, hideMacOnly) {
    document.querySelectorAll("[data-download]").forEach(function (button) {
      button.textContent = label;
      button.setAttribute("aria-disabled", "true");
      button.removeAttribute("download");
      button.removeAttribute("href");
    });
    if (hideMacOnly) document.querySelectorAll("[data-mac-only]").forEach(function (part) { part.hidden = true; });
    document.querySelectorAll("[data-download-other]").forEach(function (other) {
      other.hidden = false;
      other.innerHTML = note + '<a href="' + file + '" download>' + anyway + "</a>";
    });
  }

  function all(which, each) { document.querySelectorAll(which).forEach(each); }

  if (linux && linuxIsOut) {
    if (/aarch64|armv|arm64/.test(here)) {
      cannot("Friday needs an Intel or AMD computer", "This computer has an Arm chip, and Friday for Linux runs on 64-bit Intel or AMD. ",
        "Download for Mac anyway", true);
      return;
    }
    all("[data-download]", function (button) {
      button.textContent = "Download for Linux";
      button.setAttribute("href", "/#linux");
      button.removeAttribute("download");
    });
    all("[data-mac-only]", function (part) { part.hidden = true; });
    all("[data-not-linux]", function (part) { part.hidden = true; });
    all("[data-for-linux]", function (part) { part.hidden = false; });
    return;
  }
  if (!mac) {
    cannot(phone ? (linuxIsOut ? "Friday is for Mac and Linux" : "Friday is a Mac app") : linuxIsOut ? "Friday is for Mac and Linux for now" : "Friday is for Mac for now",
      iphone ? 'Open this page on your Mac to download it, and get <a href="/#iphone">Friday for iPhone</a> here. '
        : phone ? "Open this page on your " + (linuxIsOut ? "computer" : "Mac") + " to download it. " : linuxIsOut ? "A Windows version is coming. " : "Windows and Linux versions are coming. ",
      "Download for Mac anyway", true);
    return;
  }
  // Only Chromium browsers tell the chip; "x86" is an Intel Mac. Any other answer, or none, keeps the download.
  var data = navigator.userAgentData;
  if (!data || typeof data.getHighEntropyValues !== "function") return;
  data.getHighEntropyValues(["architecture"]).then(function (values) {
    if (values && values.architecture === "x86") {
      cannot("Friday needs an Apple silicon Mac",
        "This Mac has an Intel chip, and Friday runs on Macs with Apple silicon (M1 or later). ", "Download anyway", false);
    }
  }, function () {});
})();
