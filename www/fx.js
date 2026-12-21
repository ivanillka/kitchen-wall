/* Kitchen Wall feel kit: FX.tap FX.ok FX.err FX.done FX.swoosh FX.setQuiet kw_fx */
(function () {
  "use strict";

  var LS_KEY = "kw_fx";
  var enabled = true;
  var quiet = false;
  var ac = null;
  var acReady = false;

  try {
    var v = localStorage.getItem(LS_KEY);
    if (v === "0") enabled = false;
  } catch (e) {}

  function isOn() {
    return enabled;
  }

  function on() {
    enabled = true;
    try { localStorage.setItem(LS_KEY, "1"); } catch (e) {}
  }

  function off() {
    enabled = false;
    try { localStorage.setItem(LS_KEY, "0"); } catch (e) {}
  }

  function toggle() {
    if (enabled) off(); else on();
    return enabled;
  }

  function setQuiet(q) {
    quiet = !!q;
  }

  function ensureCtx() {
    if (acReady) return ac;
    try {
      var Ctx = window.AudioContext || window.webkitAudioContext;
      if (!Ctx) return null;
      ac = new Ctx();
      acReady = true;
    } catch (e) { ac = null; }
    return ac;
  }

  function resumeCtx() {
    var c = ensureCtx();
    if (!c) return null;
    try {
      if (c.state === "suspended") c.resume();
    } catch (e) {}
    return c;
  }

  document.addEventListener("pointerdown", function () {
    resumeCtx();
  }, { capture: true, passive: true, once: false });

  function haptic(pattern) {
    if (!enabled) return;
    try {
      if (navigator.vibrate) navigator.vibrate(pattern);
    } catch (e) {}
  }

  function gainNode(c, g) {
    var gn = c.createGain();
    gn.gain.value = g;
    gn.connect(c.destination);
    return gn;
  }

  function playTone(freq, durMs, type, vol) {
    if (!enabled || quiet) return;
    var c = resumeCtx();
    if (!c) return;
    try {
      var o = c.createOscillator();
      var g = gainNode(c, vol != null ? vol : 0.05);
      o.type = type || "sine";
      o.frequency.value = freq;
      o.connect(g);
      var t0 = c.currentTime;
      o.start(t0);
      o.stop(t0 + durMs / 1000);
    } catch (e) {}
  }

  function playNoise(durMs, vol) {
    if (!enabled || quiet) return;
    var c = resumeCtx();
    if (!c) return;
    try {
      var buf = c.createBuffer(1, Math.floor(c.sampleRate * durMs / 1000), c.sampleRate);
      var d = buf.getChannelData(0);
      for (var i = 0; i < d.length; i++) d[i] = (Math.random() * 2 - 1) * 0.35;
      var src = c.createBufferSource();
      src.buffer = buf;
      var filt = c.createBiquadFilter();
      filt.type = "bandpass";
      filt.frequency.value = 1200;
      var g = gainNode(c, vol != null ? vol : 0.04);
      src.connect(filt);
      filt.connect(g);
      var t0 = c.currentTime;
      src.start(t0);
      src.stop(t0 + durMs / 1000);
    } catch (e) {}
  }

  function cheerMascot() {
    try {
      if (window.Mascot && typeof window.Mascot.cheer === "function") window.Mascot.cheer();
    } catch (e) {}
  }

  function tap() {
    if (!enabled) return;
    haptic(8);
    playTone(1600, 18, "sine", 0.045);
    try {
      var c = resumeCtx();
      if (c && !quiet) {
        var buf = c.createBuffer(1, Math.floor(c.sampleRate * 0.012), c.sampleRate);
        var d = buf.getChannelData(0);
        for (var i = 0; i < d.length; i++) d[i] = (Math.random() * 2 - 1) * 0.2;
        var src = c.createBufferSource();
        src.buffer = buf;
        var g = gainNode(c, 0.03);
        src.connect(g);
        src.start();
      }
    } catch (e) {}
  }

  function ok() {
    if (!enabled) return;
    haptic(12);
    playTone(1046.5, 70, "sine", 0.05);
    setTimeout(function () { playTone(1318.5, 70, "sine", 0.05); }, 75);
    cheerMascot();
  }

  function err() {
    if (!enabled) return;
    haptic([30, 40, 30]);
    playTone(180, 55, "sawtooth", 0.04);
    setTimeout(function () { playTone(180, 55, "sawtooth", 0.04); }, 90);
  }

  function done() {
    if (!enabled) return;
    haptic([12, 40, 18]);
    function note(freq) {
      playTone(freq, 55, "sine", 0.05);
    }
    if (!quiet) {
      note(523.25);
      setTimeout(function () { note(659.25); }, 55);
      setTimeout(function () { note(783.99); }, 110);
    }
    cheerMascot();
  }

  function swoosh() {
    if (!enabled) return;
    playNoise(90, 0.035);
  }

  function rippleAt(el, clientX, clientY) {
    if (!enabled) return;
    if (window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches) return;
    var rect = el.getBoundingClientRect();
    var x = clientX - rect.left;
    var y = clientY - rect.top;
    var size = Math.max(rect.width, rect.height) * 1.2;
    var st = window.getComputedStyle(el).position;
    if (st === "static") {
      el.style.position = "relative";
      el.classList.add("fx-ripple-host");
    } else if (el.tagName === "BUTTON") {
      el.classList.add("fx-ripple-host");
    }
    var span = document.createElement("span");
    span.className = "fx-ripple";
    span.style.width = span.style.height = size + "px";
    span.style.left = (x - size / 2) + "px";
    span.style.top = (y - size / 2) + "px";
    var gone = false;
    function dropRipple() {
      if (gone) return;
      gone = true;
      try { span.remove(); } catch (e) {}
    }
    el.appendChild(span);
    span.addEventListener("animationend", dropRipple);
    setTimeout(dropRipple, 460);
  }

  var SEL = "button, [role=\"button\"], a, .card-chip, .help-row, .tile, .apptile, .chip, .nav-item, #nav button";

  document.addEventListener("pointerdown", function (e) {
    if (e.pointerType === "mouse" && e.button !== 0) return;
    var t = e.target;
    if (!t || !t.closest) return;
    if (t.closest("input, select, textarea")) return;
    var el = t.closest(SEL);
    if (!el) return;
    tap();
    if (el.tagName === "BUTTON" || el.classList.contains("fx-ripple-host")) {
      rippleAt(el, e.clientX, e.clientY);
    }
  }, { capture: true, passive: true });

  window.FX = {
    on: on,
    off: off,
    toggle: toggle,
    isOn: isOn,
    setQuiet: setQuiet,
    tap: tap,
    ok: ok,
    err: err,
    done: done,
    swoosh: swoosh,
    haptic: haptic
  };
})();