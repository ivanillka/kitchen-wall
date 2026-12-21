(function () {
  "use strict";

  var MASCOT_SZ = 150;
  var MOUTH_D = {
    idle: "M 88 86 Q 100 96 112 86",
    listening: "M 95 86 A 5 5 0 1 1 105 86 A 5 5 0 1 1 95 86",
    thinking: "M 92 88 L 108 88",
    responding: "M 90 84 Q 100 98 110 84",
    error: "M 88 92 Q 100 82 112 92"
  };

  var SVG_HTML =
    '<svg id="mascot-svg" viewBox="0 0 200 200" xmlns="http://www.w3.org/2000/svg">' +
    '<defs><linearGradient id="m-grad" x1="0" y1="0" x2="0" y2="1">' +
    '<stop offset="0%" stop-color="#b07cff"/><stop offset="100%" stop-color="#6f36e8"/>' +
    '</linearGradient></defs><g id="m-rig">' +
    '<g id="m-antenna-l"><line x1="82" y1="36" x2="72" y2="12" stroke="url(#m-grad)" stroke-width="5" stroke-linecap="round"/>' +
    '<circle cx="70" cy="9" r="7" fill="#b07cff"/></g>' +
    '<g id="m-antenna-r"><line x1="118" y1="36" x2="128" y2="12" stroke="url(#m-grad)" stroke-width="5" stroke-linecap="round"/>' +
    '<circle cx="130" cy="9" r="7" fill="#b07cff"/></g>' +
    '<ellipse id="m-foot-l" cx="82" cy="168" rx="16" ry="9" fill="url(#m-grad)"/>' +
    '<ellipse id="m-foot-r" cx="118" cy="168" rx="16" ry="9" fill="url(#m-grad)"/>' +
    '<rect id="m-body" x="68" y="108" width="64" height="52" rx="18" fill="url(#m-grad)"/>' +
    '<rect id="m-arm-l" x="48" y="114" width="22" height="12" rx="6" fill="url(#m-grad)" transform="rotate(-18 59 120)"/>' +
    '<rect id="m-arm-r" x="130" y="114" width="22" height="12" rx="6" fill="url(#m-grad)" transform="rotate(18 141 120)"/>' +
    '<circle id="m-head" cx="100" cy="68" r="40" fill="url(#m-grad)"/>' +
    '<ellipse id="m-visor" cx="100" cy="70" rx="30" ry="20" fill="#0d0b14"/>' +
    '<circle id="m-eye-l" cx="88" cy="68" r="7" fill="#fff"/>' +
    '<circle id="m-eye-r" cx="112" cy="68" r="7" fill="#fff"/>' +
    '<circle id="m-pupil-l" cx="89" cy="69" r="3.5" fill="#0d0b14"/>' +
    '<circle id="m-pupil-r" cx="113" cy="69" r="3.5" fill="#0d0b14"/>' +
    '<path id="m-mouth" fill="none" stroke="#fff" stroke-width="3" stroke-linecap="round" d="M 88 86 Q 100 96 112 86"/>' +
    '<g id="m-dots"><circle class="md md1" cx="118" cy="42" r="3"/>' +
    '<circle class="md md2" cx="128" cy="42" r="3"/><circle class="md md3" cx="138" cy="42" r="3"/>' +
    '<text class="m-zzz" x="108" y="40">z z z</text></g></g></svg>';

  var opts = {
    getState: function () { return "idle"; },
    getSleepy: function () { return false; },
    onMove: null,
    onWake: null
  };

  var errUntil = 0, errT = null, blinkT = null, gazeT = null;
  var gx = 0, gy = 0;
  var mounted = false, drag = null;

  function elMascot() {
    return document.getElementById("mascot");
  }

  function bounds() {
    var vw = window.innerWidth, vh = window.innerHeight;
    return {
      minX: 8, minY: 8,
      maxX: Math.max(8, vw - MASCOT_SZ - 8),
      maxY: Math.max(8, vh - MASCOT_SZ - 8),
      vw: vw, vh: vh
    };
  }

  function defaultXY() {
    var vw = window.innerWidth, vh = window.innerHeight;
    return { x: vw - 16 - MASCOT_SZ, y: vh - 96 - MASCOT_SZ };
  }

  function setXY(x, y) {
    var b = bounds();
    var nx = Math.min(b.maxX, Math.max(b.minX, x));
    var ny = Math.min(b.maxY, Math.max(b.minY, y));
    var m = elMascot();
    if (!m) return { x: nx, y: ny };
    m.style.setProperty("--mx", nx + "px");
    m.style.setProperty("--my", ny + "px");
    return { x: nx, y: ny };
  }

  function savePos(x, y) {
    var b = bounds();
    var fx = b.maxX > b.minX ? (x - b.minX) / (b.maxX - b.minX) : 1;
    var fy = b.maxY > b.minY ? (y - b.minY) / (b.maxY - b.minY) : 1;
    try {
      localStorage.setItem("kw_mascot_pos", JSON.stringify({
        x: Math.min(1, Math.max(0, fx)),
        y: Math.min(1, Math.max(0, fy))
      }));
    } catch (e) {}
  }

  function restorePos() {
    var x, y;
    try {
      var raw = localStorage.getItem("kw_mascot_pos");
      if (raw) {
        var j = JSON.parse(raw);
        var b = bounds();
        x = b.minX + (Number(j.x) || 0) * (b.maxX - b.minX);
        y = b.minY + (Number(j.y) || 0) * (b.maxY - b.minY);
      }
    } catch (e) {}
    if (x == null) {
      var d = defaultXY();
      x = d.x;
      y = d.y;
    }
    return setXY(x, y);
  }

  function gazeLocked() {
    var m = elMascot();
    return m && (m.classList.contains("st-thinking") || m.classList.contains("st-error"));
  }

  function applySleepy() {
    var m = elMascot();
    if (!m) return false;
    var sleepy = !!opts.getSleepy();
    var was = m.classList.contains("sleepy");
    m.classList.toggle("sleepy", sleepy);
    if (was !== sleepy) scheduleBlink();
    return sleepy;
  }

  function setState(state) {
    var m = elMascot();
    if (!m) return;
    var states = ["st-idle", "st-listening", "st-thinking", "st-responding", "st-error"];
    states.forEach(function (c) { m.classList.remove(c); });
    var key = state === "idle" ? "st-idle" : "st-" + state;
    if (states.indexOf(key) >= 0) m.classList.add(key);
    var mouth = document.getElementById("m-mouth");
    if (mouth && MOUTH_D[state]) mouth.setAttribute("d", MOUTH_D[state]);
    var pl = document.getElementById("m-pupil-l");
    var pr = document.getElementById("m-pupil-r");
    if (pl) pl.style.transform = "";
    if (pr) pr.style.transform = "";
    if (gx || gy) {
      var gl = gx + "px", gyStr = gy + "px";
      if (state !== "thinking" && state !== "error") {
        if (pl) pl.style.transform = "translate(" + gl + "," + gyStr + ")";
        if (pr) pr.style.transform = "translate(" + gl + "," + gyStr + ")";
      }
    }
    applySleepy();
  }

  function sync() {
    if (Date.now() < errUntil) return;
    var s = opts.getState();
    if (s !== "idle" && s !== "listening" && s !== "thinking" && s !== "responding" && s !== "error") s = "idle";
    setState(s);
  }

  function flashError(ms) {
    errUntil = Date.now() + ms;
    setState("error");
    clearTimeout(errT);
    errT = setTimeout(function () { errUntil = 0; sync(); }, ms);
  }

  function scheduleBlink() {
    clearTimeout(blinkT);
    var m = elMascot();
    var sleepy = m && m.classList.contains("sleepy");
    var delay = sleepy ? 5200 + Math.random() * 5800 : 2500 + Math.random() * 3500;
    var blinkMs = sleepy ? 280 : 160;
    blinkT = setTimeout(function () {
      var el = elMascot();
      if (el) {
        el.classList.add("blink");
        setTimeout(function () {
          if (el) el.classList.remove("blink");
          scheduleBlink();
        }, blinkMs);
      } else scheduleBlink();
    }, delay);
  }

  function setGaze(px, py) {
    var m = elMascot();
    if (!m || gazeLocked()) return;
    var r = m.getBoundingClientRect();
    var cx = r.left + r.width / 2, cy = r.top + r.height * 0.38;
    var dx = px - cx, dy = py - cy;
    var len = Math.sqrt(dx * dx + dy * dy) || 1;
    var max = 4;
    gx = (dx / len) * Math.min(max, len / 40);
    gy = (dy / len) * Math.min(max, len / 40);
    var gl = gx + "px", gyStr = gy + "px";
    var pl = document.getElementById("m-pupil-l");
    var pr = document.getElementById("m-pupil-r");
    if (pl) pl.style.transform = "translate(" + gl + "," + gyStr + ")";
    if (pr) pr.style.transform = "translate(" + gl + "," + gyStr + ")";
  }

  function decayGaze() {
    clearTimeout(gazeT);
    gazeT = setTimeout(function () {
      gx = gy = 0;
      if (gazeLocked()) return;
      var pl = document.getElementById("m-pupil-l");
      var pr = document.getElementById("m-pupil-r");
      if (pl) pl.style.transform = "";
      if (pr) pr.style.transform = "";
    }, 1500);
  }

  function rect() {
    var m = elMascot();
    if (!m) return null;
    var r = m.getBoundingClientRect();
    if (r.width < 8 || r.height < 8) return null;
    if (r.right < 4 || r.bottom < 4 || r.left > window.innerWidth - 4 || r.top > window.innerHeight - 4) return null;
    return r;
  }

  function wake() {
    var m = elMascot();
    if (m) m.classList.remove("sleepy");
    applySleepy();
  }

  function fireOnMove() {
    if (typeof opts.onMove === "function") opts.onMove();
  }

  function onResize() {
    restorePos();
    sync();
    fireOnMove();
  }

  function wireDrag(m) {
    m.addEventListener("pointerdown", function (e) {
      e.stopPropagation();
      if (opts.getSleepy()) {
        if (typeof opts.onWake === "function") opts.onWake();
        m.classList.remove("sleepy");
      }
      drag = {
        id: e.pointerId,
        x0: e.clientX, y0: e.clientY,
        mx0: parseFloat(m.style.getPropertyValue("--mx")) || 0,
        my0: parseFloat(m.style.getPropertyValue("--my")) || 0,
        moved: 0
      };
      try { m.setPointerCapture(e.pointerId); } catch (err) {}
      m.classList.add("dragging");
    });
    m.addEventListener("pointermove", function (e) {
      if (!drag || e.pointerId !== drag.id) return;
      var dx = e.clientX - drag.x0, dy = e.clientY - drag.y0;
      drag.moved = Math.max(drag.moved, Math.hypot(dx, dy));
      var p = setXY(drag.mx0 + dx, drag.my0 + dy);
      drag.lastX = p.x;
      drag.lastY = p.y;
      fireOnMove();
      setGaze(e.clientX, e.clientY);
      decayGaze();
    });
    m.addEventListener("pointerup", function (e) {
      if (!drag || e.pointerId !== drag.id) return;
      m.classList.remove("dragging");
      try { m.releasePointerCapture(e.pointerId); } catch (err) {}
      var moved = drag.moved;
      var ly = drag.lastY != null ? drag.lastY : parseFloat(m.style.getPropertyValue("--my")) || 0;
      var lx = drag.lastX != null ? drag.lastX : parseFloat(m.style.getPropertyValue("--mx")) || 0;
      drag = null;
      if (moved > 6) {
        var b = bounds();
        var mid = b.minX + (b.maxX - b.minX) / 2;
        var snapX = lx + MASCOT_SZ / 2 < mid ? b.minX : b.maxX;
        var fin = setXY(snapX, ly);
        savePos(fin.x, fin.y);
        fireOnMove();
      } else {
        m.classList.add("poked");
        m.classList.add("blink");
        setTimeout(function () {
          m.classList.remove("poked");
          m.classList.remove("blink");
          scheduleBlink();
        }, 500);
      }
      applySleepy();
    });
    m.addEventListener("pointercancel", function () {
      drag = null;
      m.classList.remove("dragging");
    });
  }

  function mount(mountOpts) {
    if (mountOpts) {
      if (typeof mountOpts.getState === "function") opts.getState = mountOpts.getState;
      if (typeof mountOpts.getSleepy === "function") opts.getSleepy = mountOpts.getSleepy;
      if (mountOpts.onMove != null) opts.onMove = mountOpts.onMove;
      if (mountOpts.onWake != null) opts.onWake = mountOpts.onWake;
    }
    var m = elMascot();
    if (!m) {
      m = document.createElement("div");
      m.id = "mascot";
      m.setAttribute("aria-hidden", "true");
      m.innerHTML = SVG_HTML;
      document.body.appendChild(m);
    }
    if (!mounted) {
      mounted = true;
      wireDrag(m);
      document.addEventListener("pointermove", function (e) {
        if (e.pointerType === "touch" && drag) return;
        setGaze(e.clientX, e.clientY);
        decayGaze();
      }, { passive: true });
      document.addEventListener("pointerup", decayGaze, { passive: true });
      window.addEventListener("resize", onResize);
      window.addEventListener("orientationchange", function () {
        setTimeout(onResize, 100);
      });
    }
    restorePos();
    scheduleBlink();
    sync();
  }

  window.Mascot = {
    mount: mount,
    setState: setState,
    sync: sync,
    flashError: flashError,
    rect: rect,
    bounds: bounds,
    setXY: setXY,
    savePos: savePos,
    restorePos: restorePos,
    getSize: function () { return MASCOT_SZ; },
    wake: wake
  };
})();