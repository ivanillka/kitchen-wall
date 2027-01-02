/* sprite symbol ids: i-hat, i-timer, i-scan, … */
(function () {
  var ICONS = {
    more: '<circle cx="5" cy="12" r="2"/><circle cx="12" cy="12" r="2"/><circle cx="19" cy="12" r="2"/>',
    hat:
      '<path d="M6 12a4 4 0 1 1 2-7.5 5 5 0 0 1 8 0A4 4 0 1 1 18 12v6a1 1 0 0 1-1 1H7a1 1 0 0 1-1-1z"/><path d="M6 16h12"/>',
    scan:
      '<path d="M4 8V6a2 2 0 0 1 2-2h2M16 4h2a2 2 0 0 1 2 2v2M20 16v2a2 2 0 0 1-2 2h-2M8 20H6a2 2 0 0 1-2-2v-2"/><path d="M4 12h16"/>',
    timer:
      '<circle cx="12" cy="13" r="7.5"/><path d="M12 9.5V13l2.5 1.5M9.5 3h5"/>',
    lamp: '<path d="M9 18h6M10 21h4M12 3a6 6 0 0 0-3.5 10.9c.6.5.9 1.2.9 2.1h5.2c0-.9.3-1.6.9-2.1A6 6 0 0 0 12 3z"/>',
    gear:
      '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>',
    mic:
      '<rect x="9" y="3" width="6" height="11" rx="3"/><path d="M5 11a7 7 0 0 0 14 0M12 18v3M8 21h8"/>',
    fridge:
      '<rect x="6" y="3" width="12" height="18" rx="2"/><path d="M6 10h12M9 6.5v2M9 13.5v2.5"/>',
    x: '<path d="M6 6l12 12M18 6L6 18"/>',
    left: '<path d="M15 5l-7 7 7 7"/>',
    right: '<path d="M9 5l7 7-7 7"/>',
    camera:
      '<path d="M4 8h3l1.5-2h7L17 8h3a1 1 0 0 1 1 1v9a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1V9a1 1 0 0 1 1-1z"/><circle cx="12" cy="13.5" r="3.2"/>',
    speak: '<path d="M4 9v6h4l5 4V5L8 9H4z"/><path d="M16.5 8.5a5 5 0 0 1 0 7M19 6a8.5 8.5 0 0 1 0 12"/>',
    repeat:
      '<path d="M17 2l4 4-4 4"/><path d="M3 11V9a3 3 0 0 1 3-3h15"/><path d="M7 22l-4-4 4-4"/><path d="M21 13v2a3 3 0 0 1-3 3H3"/>',
    pause: '<path d="M8 5v14M16 5v14"/>',
    play: '<path d="M7 5l12 7-12 7z"/>',
    plus: '<path d="M12 5v14M5 12h14"/>',
    minus: '<path d="M5 12h14"/>',
    check: '<path d="M5 12.5l4.5 4.5L19 7"/>',
    pot:
      '<path d="M4 10h16v6a4 4 0 0 1-4 4H8a4 4 0 0 1-4-4z"/><path d="M2 10h20M9 10V7a3 3 0 0 1 6 0v3M7 21h10"/>',
    todo:
      '<path d="M4 7h16M4 12h16M4 17h10"/><path d="M16.5 17l2 2 3.5-4"/>',
    baby: '<circle cx="12" cy="12" r="8"/><path d="M9 11h.01M15 11h.01M9.5 15a3.5 3.5 0 0 0 5 0"/>',
    alert:
      '<path d="M12 3.5 3.5 19h17L12 3.5z"/><path d="M12 9v4.5M12 16.5h.01"/>',
    home: '<path d="M4 11l8-7 8 7v8a1 1 0 0 1-1 1h-5v-6h-4v6H5a1 1 0 0 1-1-1z"/>',
    apps:
      '<rect x="4" y="4" width="7" height="7" rx="1.5"/><rect x="13" y="4" width="7" height="7" rx="1.5"/><rect x="4" y="13" width="7" height="7" rx="1.5"/><rect x="13" y="13" width="7" height="7" rx="1.5"/>',
    map:
      '<path d="M4 6l6-2 6 2 4-1.5v13l-6 2-6-2-6 2V4.5l4 1.5z"/><path d="M10 4v13M16 6v13"/>',
    media: '<circle cx="12" cy="12" r="9"/><path d="M10 8.5v7l6-3.5z"/>',
  };

  if (!document.getElementById("kwIcons")) {
    var root = document.createElementNS("http://www.w3.org/2000/svg", "svg");
    root.setAttribute("id", "kwIcons");
    root.setAttribute("aria-hidden", "true");
    root.setAttribute(
      "style",
      "position:absolute;width:0;height:0;overflow:hidden",
    );
    Object.keys(ICONS).forEach(function (name) {
      var sym = document.createElementNS("http://www.w3.org/2000/svg", "symbol");
      sym.setAttribute("id", "i-" + name);
      sym.setAttribute("viewBox", "0 0 24 24");
      sym.innerHTML = ICONS[name];
      root.appendChild(sym);
    });
    document.body.appendChild(root);
  }

  window.ic = function (name, cls) {
    if (!name || !document.getElementById("i-" + name)) return String(name || "");
    return (
      '<svg class="ico' +
      (cls ? " " + cls : "") +
      '" aria-hidden="true"><use href="#i-' +
      name +
      '"/></svg>'
    );
  };
})();