import { writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import * as k from "./kit/iso-kit.mjs";
import { kitScript } from "./inline-kit.mjs";

const HERE = dirname(fileURLToPath(import.meta.url));
const theme = process.argv.includes("--light") ? "light" : "dark";

const WIDTH = 640;
const HEIGHT = 500;

// ---- the bench -------------------------------------------------------------
const PLATE = { x: -220, y: -80, w: 440, d: 160, r: 10 };
const PLATE_H = 12;
const FOOT_H = 5;
const LABEL = { x: 118, y: 50, w: 76, d: 14, r: 1.5 };
const RULE = { x: -212, y: 66, w: 92, d: 7, r: 1 };

// ---- the fridge cabinet (cutaway, left) ------------------------------------
const CAB = { x: -212, y: -46, w: 88, d: 88, r: 3 };
const CAB_H = 118;
const CAB_TOP = 126;
const SHELF_Z = [10, 44, 78];
const SHELF_H = 3;
const SHELF_PLAN = { x: -205, y: -40, w: 81, d: 82, r: 1 };

// Twelve product slots: four per shelf, bottom shelf first. They sit along the
// front edge of each shelf so the shelf above never covers them in projection.
const PRODUCTS = [
  { shelf: 0, kind: "jar", x: -196, y: 30, r: 6, h: 13 },
  { shelf: 0, kind: "box", x: -176, y: 31, w: 15, d: 13, h: 12 },
  { shelf: 0, kind: "tin", x: -158, y: 29, r: 5.4, h: 15 },
  { shelf: 0, kind: "bottle", x: -143, y: 31, r: 4.6, h: 17 },
  { shelf: 1, kind: "tin", x: -195, y: 29, r: 5.2, h: 13 },
  { shelf: 1, kind: "jar", x: -176, y: 31, r: 5.6, h: 12 },
  { shelf: 1, kind: "box", x: -157, y: 30, w: 14, d: 16, h: 15 },
  { shelf: 1, kind: "jar", x: -141, y: 30, r: 5.4, h: 14 },
  { shelf: 2, kind: "bottle", x: -196, y: 30, r: 4.4, h: 16 },
  { shelf: 2, kind: "box", x: -176, y: 31, w: 16, d: 12, h: 11 },
  { shelf: 2, kind: "tin", x: -157, y: 29, r: 5, h: 14 },
  { shelf: 2, kind: "jar", x: -141, y: 31, r: 5.6, h: 13 },
];

// ---- the scanner gantry (top) ----------------------------------------------
const RAIL = { x: -118, y: -30, w: 92, d: 8, r: 1.5 };
const RAIL_Z = 96;
const RAIL_H = 8;
const RAIL_TOP = RAIL_Z + RAIL_H;
const POSTS = [[-112, -26], [-32, -26]];
const HOME_X = -104;
const SCAN_X = -70;
const HEAD_Y = 10;
const HEAD_Z = 78;
const PLATFORM = { x: -102, y: -8, w: 62, d: 40, r: 3 };
const PLATFORM_Z = 4;
const PLATFORM_TOP = 5;
const PIECE = { x: -85, y: 3, w: 18, d: 14 };
const PIECE_TOP = 19;
const SCAN_BTN = [-93, 24];

// ---- the dial gauge (subject, lit) -----------------------------------------
const DIAL = [18, -12];
const DIAL_R = 24;
const DIAL_Z = 52;
const DIAL_H = 11;
const DIAL_TOP = DIAL_Z + DIAL_H;
const MAX_DAYS = 14;
const ARC_FROM = (-120 * Math.PI) / 180;
const ARC_SPAN = (240 * Math.PI) / 180;

// ---- the drum counter ------------------------------------------------------
const COUNTER = { x: 56, y: 46, w: 56, d: 28, r: 2 };
const COUNTER_H = 34;
const COUNTER_FRONT = COUNTER.y + COUNTER.d;
const BEZEL = { x: 60, y: COUNTER_FRONT, w: 48, d: 2.2, r: 1 };
const GLASS_Y = COUNTER_FRONT + 2.2;
const GLASS_Z = 9;
const GLASS_W = 44;
const GLASS_H = 18;

// ---- the ticket printer and the three chutes (front bottom) ----------------
const PRINTER = { x: -92, y: 46, w: 74, d: 30, r: 2 };
const PRINTER_H = 21;
const LID = { x: -90, y: 48, w: 70, d: 22, r: 1.5 };
const LID_TOP = 25;
const SLOT = { x: -76, y: 50.2, w: 56, d: 2.4, r: 1 };
const STRIP = { x: -76, y: 53, w: 56, d: 18, r: 0.6 };
const STRIP_Z = LID_TOP + 0.4;
const STRIP_TOP = STRIP_Z + 0.6;
const STRIP_CLIP = { x: -78, y: 50, w: 60, d: 25.8 };
const TEAR = { x: -88, y: 73.4, w: 66, d: 2.4, r: 0.8 };
const TICK_BTN = [-84, 58];
const TICKET_ROWS = ["использовано", "выброшено", "в список"];
const ROW_PITCH = 6;
const CHUTES = [0, 1, 2].map((index) => ({ x: -10 + index * 16, y: 48 }));
const CHUTE = { w: 14, d: 26 };
const SLIP = { w: 11, d: 6.5 };

// ---- the expiry lamp and the audit spool (right) ---------------------------
const LAMP = [110, -30];
const LAMP_BLOCK = { x: 105.5, y: -34.5, w: 9, d: 9, r: 2 };
const SPOOL = [158, 0];

const P = k.fitProjection(
  [
    ...k.boxCorners(PLATE, -PLATE_H - FOOT_H, 0),
    [CAB.x, CAB.y, CAB_TOP],
    [CAB.x + CAB.w, CAB.y, CAB_TOP],
    [CAB.x, CAB.y + CAB.d, CAB_TOP],
    [RAIL.x, RAIL.y, RAIL_TOP],
    [RAIL.x + RAIL.w, RAIL.y + RAIL.d, RAIL_TOP],
    [DIAL[0] - DIAL_R, DIAL[1] + DIAL_R, DIAL_TOP],
    [DIAL[0] + DIAL_R, DIAL[1] - DIAL_R, DIAL_TOP],
    [SPOOL[0], SPOOL[1], 30],
  ],
  WIDTH,
  HEIGHT,
  { pad: 26, azimuth: 42 },
);

const at = (point) => k.iso(point, P);
const S = (paths, style) => k.solidSvg(paths, style);
const L = (d, style) => k.lineSvg(d, style);
const D = (points, style) => k.dotsSvg(points, style);
const byDepth = (points) => [...points].sort((a, b) => k.depthOf([a[0], a[1], 0], P) - k.depthOf([b[0], b[1], 0], P));
const depthAt = (z) => (a, b) => k.depthOf([a[0], a[1], z], P) - k.depthOf([b[0], b[1], z], P);

// ---- base plate: heavy slab, four feet, corner screws, label, ruler --------
function plate() {
  const out = [`<path class="iso-halo" d="${k.haloOf(PLATE, -PLATE_H - FOOT_H, PLATE_H, P)}"/>`];
  for (const [x, y] of byDepth(k.corners(PLATE, 26))) {
    out.push(S(k.cylinder(x, y, 7.6, -PLATE_H - FOOT_H, 1.6, P, 28), { tone: "lo" }));
    out.push(S(k.cylinder(x, y, 5.8, -PLATE_H - FOOT_H + 1.6, FOOT_H - 1.6, P, 28), { tone: "mid" }));
    out.push(L(k.sideArc(x, y, 5.8, -PLATE_H - 1.4, P, 20), { tone: "faint" }));
  }
  out.push(S(k.slabOf(PLATE, -PLATE_H, PLATE_H, P, 8, 2.2), { tone: "mid" }));
  out.push(L(k.planOutline(k.insetPlan(PLATE, 6), 0, P), { tone: "lo" }));
  const screws = k.corners(PLATE, 12);
  out.push(L(screws.map(([x, y]) => k.ring(x, y, 2.3, 0, P, 16)).join(""), { tone: "lo" }));
  out.push(D(screws.map(([x, y]) => at([x, y, 0])), { size: 0.5 }));
  // engraved label plate
  out.push(S(k.slabOf(LABEL, 0, 1.2, P, 3, 0.4), { tone: "mid" }));
  out.push(L(k.planOutline(k.insetPlan(LABEL, 1.8), 1.2, P, 3), { tone: "lo" }));
  out.push(D([at([LABEL.x + 4, LABEL.y + LABEL.d / 2, 1.2]), at([LABEL.x + LABEL.w - 4, LABEL.y + LABEL.d / 2, 1.2])], { size: 0.5 }));
  out.push(k.faceTextSvg(k.topMatrix([LABEL.x + LABEL.w / 2, LABEL.y + LABEL.d / 2 + 2.4], 1.2, P, "x"), "KITCHEN WALL", { size: 6.4, tone: "mid", anchor: "middle" }));
  // ruler strip
  out.push(S(k.slabOf(RULE, 0, 0.6, P, 3), { tone: "lo", crease: "none" }));
  const ticks = k.topTicks(RULE.x + 4, RULE.x + RULE.w - 4, 4, 5, RULE.y + 0.8, 0.6, [2, 3.6], P);
  out.push(L(ticks.minor, { tone: "lo" }), L(ticks.major, { tone: "mid" }));
  out.push(D([at([RULE.x + 2, RULE.y + 3.5, 0.6]), at([RULE.x + RULE.w - 2, RULE.y + 3.5, 0.6])], { size: 0.45 }));
  return out.join("");
}

// ---- one product on a shelf ------------------------------------------------
function product(item, base) {
  const out = [];
  const { kind, x, y } = item;
  if (kind === "jar") {
    out.push(S(k.cylinder(x, y, item.r, base, item.h, P, 28, 0.5), { tone: "mid" }));
    out.push(L(k.sideArc(x, y, item.r, base + item.h - 3.4, P, 20), { tone: "faint" }));
    out.push(S(k.cylinder(x, y, item.r + 0.5, base + item.h, 2.4, P, 28), { tone: "hi", crease: "lo" }));
    out.push(S(k.cylinder(x, y, 2.2, base + item.h + 2.4, 1.4, P, 18), { tone: "mid" }));
  } else if (kind === "tin") {
    out.push(S(k.cylinder(x, y, item.r, base, item.h, P, 28, 0.5), { tone: "mid" }));
    out.push(L(k.ring(x, y, item.r - 1.1, base + item.h, P, 28), { tone: "lo" }));
    out.push(L(k.sideArc(x, y, item.r, base + item.h - 2.6, P, 20), { tone: "faint" }));
  } else if (kind === "box") {
    const plan = { x: x - item.w / 2, y: y - item.d / 2, w: item.w, d: item.d, r: 1.2 };
    out.push(S(k.slabOf(plan, base, item.h, P, 4, 0.6), { tone: "mid" }));
    out.push(L(k.planOutline(k.insetPlan(plan, 2.2), base + item.h, P, 4), { tone: "faint" }));
    out.push(L(k.lineOnTop([plan.x + 2.4, plan.y + plan.d / 2], [plan.x + plan.w - 2.4, plan.y + plan.d / 2], base + item.h, P), { tone: "faint" }));
  } else {
    out.push(S(k.cylinder(x, y, item.r, base, item.h, P, 28, 0.6), { tone: "mid" }));
    out.push(L(k.sideArc(x, y, item.r, base + item.h - 4, P, 20), { tone: "faint" }));
    out.push(S(k.cylinder(x, y, item.r * 0.62, base + item.h, 2.6, P, 24), { tone: "mid", crease: "none" }));
    out.push(S(k.cylinder(x, y, item.r * 0.4, base + item.h + 2.6, 3.4, P, 20), { tone: "mid", crease: "none" }));
    out.push(S(k.cylinder(x, y, item.r * 0.48, base + item.h + 6, 1.8, P, 20), { tone: "hi", crease: "lo" }));
  }
  return out.join("");
}

// ---- cutaway fridge cabinet: carcass, three shelves, twelve slots ----------
function cabinet() {
  const out = [];
  out.push(S(k.slabOf({ x: CAB.x, y: CAB.y, w: 7, d: CAB.d, r: 1 }, 0, CAB_H, P, 3), { tone: "mid", crease: "none" }));
  out.push(S(k.slabOf({ x: CAB.x, y: CAB.y, w: CAB.w, d: 6, r: 1 }, 0, CAB_H, P, 3), { tone: "mid", crease: "none" }));
  out.push(S(k.slabOf({ x: CAB.x + 7, y: CAB.y + 6, w: CAB.w - 7, d: CAB.d - 6, r: 1 }, 0, SHELF_Z[0], P, 4, 0.5), { tone: "mid" }));
  // shelf brackets down the back wall
  for (let z = 20; z < CAB_H - 6; z += 16) {
    out.push(L(k.segment([CAB.x + 7.2, CAB.y + 10, z], [CAB.x + 7.2, CAB.y + CAB.d - 8, z], P), { tone: "faint" }));
  }
  SHELF_Z.forEach((z, shelf) => {
    out.push(S(k.slabOf(SHELF_PLAN, z, SHELF_H, P, 4, 0.4), { tone: "mid" }));
    out.push(L(k.lineOnTop([SHELF_PLAN.x + 2, SHELF_PLAN.y + SHELF_PLAN.d - 0.8], [SHELF_PLAN.x + SHELF_PLAN.w - 2, SHELF_PLAN.y + SHELF_PLAN.d - 0.8], z + SHELF_H, P), { tone: "hi" }));
    const items = PRODUCTS.map((item, index) => ({ item, index }))
      .filter(({ item }) => item.shelf === shelf)
      .sort((a, b) => k.depthOf([a.item.x, a.item.y, z], P) - k.depthOf([b.item.x, b.item.y, z], P));
    for (const { item, index } of items)
      out.push(`<g data-part="slot" data-i="${index}">${product(item, z + SHELF_H)}</g>`);
  });
  out.push(S(k.slabOf({ x: CAB.x, y: CAB.y + CAB.d - 4, w: CAB.w, d: 4, r: 1 }, 0, 9, P, 3, 0.4), { tone: "mid" }));
  out.push(S(k.slabOf({ x: CAB.x + CAB.w - 6, y: CAB.y + CAB.d - 6, w: 6, d: 6, r: 1 }, 0, CAB_H, P, 3), { tone: "mid", crease: "none" }));
  out.push(S(k.slabOf({ x: CAB.x - 4, y: CAB.y - 4, w: CAB.w + 8, d: CAB.d + 8, r: 4 }, CAB_H, CAB_TOP - CAB_H, P, 5, 1.4), { tone: "mid" }));
  out.push(S(k.slabOf({ x: -198, y: -28, w: 30, d: 16, r: 2 }, CAB_TOP, 1.6, P, 4, 0.4), { tone: "lo" }));
  out.push(D([[-192, -20], [-188, -20], [-184, -20], [-180, -20], [-176, -20]].map(([x, y]) => at([x, y, CAB_TOP + 1.6])), { size: 0.45 }));
  out.push(L(k.lineOnTop([-198, -26], [-168, -14], CAB_TOP + 1.6, P), { tone: "faint" }));
  return out.join("");
}

// ---- scanner gantry: two posts, a rail with a tick ruler, the carriage -----
function gantry() {
  const out = [];
  for (const [px, py] of POSTS) {
    out.push(S(k.cylinder(px, py, 8, 0, 4, P, 32, 0.6), { tone: "mid" }));
    out.push(L(k.ring(px, py, 5.4, 4, P, 28), { tone: "faint" }));
    out.push(S(k.cylinder(px, py, 5, 4, RAIL_Z - 9, P, 28), { tone: "mid", crease: "none" }));
    out.push(L([18, 40, 62].map((z) => k.sideArc(px, py, 5, z, P, 20)).join(""), { tone: "faint" }));
    out.push(S(k.slabOf({ x: px - 7.5, y: RAIL.y - 1.6, w: 15, d: RAIL.d + 3.2, r: 1.8 }, RAIL_Z - 5, 5, P, 4, 0.5), { tone: "mid" }));
  }
  out.push(S(k.slabOf(RAIL, RAIL_Z, RAIL_H, P, 4, 0.8), { tone: "mid" }));
  out.push(L(k.planOutline(k.insetPlan(RAIL, 1.4), RAIL_TOP, P, 3), { tone: "faint" }));
  const ticks = k.topTicks(RAIL.x + 5, RAIL.x + RAIL.w - 5, 4, 5, RAIL.y + 0.9, RAIL_TOP, [1.6, 3.2], P);
  out.push(L(ticks.minor, { tone: "lo" }), L(ticks.major, { tone: "mid" }));
  out.push(S(k.slabOf({ x: RAIL.x + 7, y: RAIL.y + 3.6, w: RAIL.w - 14, d: 2.4, r: 0.8 }, RAIL_TOP, 0.8, P, 3), { tone: "hi", crease: "lo" }));
  out.push(S(k.slabOf({ x: RAIL.x + RAIL.w - 6, y: RAIL.y + 1.5, w: 5, d: 5.5, r: 1 }, RAIL_TOP, 3, P, 3, 0.4), { tone: "mid" }));
  out.push(D([at([RAIL.x + RAIL.w - 3.5, RAIL.y + 4, RAIL_TOP + 3])], { size: 0.45, tone: "hi" }));
  return out.join("");
}

// The carriage rides the rail: saddle, hanger, arm, head with the laser aperture.
function carriage() {
  const out = [];
  out.push(S(k.slabOf({ x: -11, y: -31.5, w: 22, d: 11, r: 1.6 }, RAIL_TOP, 5, P, 4, 0.6), { tone: "mid" }));
  out.push(L(k.planOutline(k.insetPlan({ x: -11, y: -31.5, w: 22, d: 11, r: 1.6 }, 2), RAIL_TOP + 5, P, 4), { tone: "faint" }));
  out.push(S(k.cylinder(7, -29, 3, RAIL_TOP + 5, 3.4, P, 24), { tone: "mid" }));
  out.push(L(k.knurl(7, -29, 3, RAIL_TOP + 5, RAIL_TOP + 8.4, 20, P), { tone: "lo" }));
  out.push(L(k.lineOnTop([7, -29], [9.6, -29], RAIL_TOP + 8.4, P), { tone: "hi" }));
  out.push(S(k.slabOf({ x: -4, y: -20.5, w: 8, d: 9, r: 1.4 }, 90, RAIL_TOP - 90, P, 3, 0.4), { tone: "mid", crease: "none" }));
  out.push(S(k.slabOf({ x: -4, y: -20.5, w: 8, d: 32.5, r: 1.6 }, 86, 4, P, 4, 0.4), { tone: "mid" }));
  out.push(D([at([0, -9, 90]), at([0, -1, 90])], { size: 0.45 }));
  out.push(S(k.slabOf({ x: -7.2, y: 1, w: 14.4, d: 10.5, r: 2.4 }, HEAD_Z, 8, P, 4, 0.9), { tone: "hi", crease: "lo" }));
  out.push(L(k.segment([-4.6, 11.5, 82.4], [4.6, 11.5, 82.4], P), { tone: "red" }));
  out.push(D([at([-4.6, 3, 86]), at([4.6, 3, 86])], { size: 0.45 }));
  return out.join("");
}

// ---- scan platform, the piece being scanned, the brass СКАН button --------
function platform() {
  const out = [];
  out.push(S(k.slabOf(PLATFORM, 0, PLATFORM_Z, P, 5, 1), { tone: "mid" }));
  out.push(S(k.slabOf(k.insetPlan(PLATFORM, 4), PLATFORM_Z, PLATFORM_TOP - PLATFORM_Z, P, 4), { tone: "lo", crease: "none" }));
  for (const x of [PLATFORM.x + 2.2, PLATFORM.x + PLATFORM.w - 4.4])
    out.push(S(k.slabOf({ x, y: PLATFORM.y + 3, w: 2.2, d: PLATFORM.d - 6, r: 0.8 }, PLATFORM_TOP, 1.6, P, 2), { tone: "mid", crease: "lo" }));
  out.push(L(k.planOutline(k.insetPlan(PLATFORM, 6.4), PLATFORM_TOP, P, 4), { tone: "faint" }));
  const piece = { x: PIECE.x, y: PIECE.y, w: PIECE.w, d: PIECE.d, r: 1.6 };
  out.push(S(k.slabOf(piece, PLATFORM_TOP, PIECE_TOP - PLATFORM_TOP, P, 4, 0.8), { tone: "hi", crease: "lo" }));
  out.push(L(k.planOutline(k.insetPlan(piece, 2), PIECE_TOP, P, 4), { tone: "faint" }));
  out.push(L(k.lineOnTop([PIECE.x + 2.4, PIECE.y + PIECE.d / 2], [PIECE.x + PIECE.w - 2.4, PIECE.y + PIECE.d / 2], PIECE_TOP, P), { tone: "faint" }));
  const [bx, by] = SCAN_BTN;
  out.push(S(k.cylinder(bx, by, 5.8, PLATFORM_TOP, 2.4, P, 32, 0.5), { tone: "mid" }));
  out.push(L(k.ring(bx, by, 6.4, PLATFORM_TOP, P, 28), { tone: "lo" }));
  out.push(`<g data-part="btn-scan" data-hit="scan">${[
    S(k.cylinder(bx, by, 4.4, PLATFORM_TOP + 2.4, 4.2, P, 32, 0.8), { tone: "hi", crease: "lo" }),
    L(k.knurl(bx, by, 4.4, PLATFORM_TOP + 4, PLATFORM_TOP + 6.6, 26, P, 0.4), { tone: "lo" }),
    L(k.ring(bx, by, 2.6, PLATFORM_TOP + 6.6, P, 24), { tone: "lo" }),
    D([at([bx, by, PLATFORM_TOP + 6.6])], { size: 0.55, tone: "hi" }),
  ].join("")}</g>`);
  return out.join("");
}

// ---- the dial gauge: days to expiry, red sector at one day ------------------
function dial() {
  const out = [];
  const [x, y] = DIAL;
  out.push(S(k.cylinder(x, y, 11.5, 0, 4.4, P, 36, 0.8), { tone: "mid" }));
  out.push(L(k.ring(x, y, 8.4, 4.4, P, 32), { tone: "faint" }));
  out.push(S(k.cylinder(x, y, 6.6, 4.4, DIAL_Z - 12, P, 30), { tone: "mid", crease: "none" }));
  out.push(L([16, 30, 42].map((z) => k.sideArc(x, y, 6.6, z, P, 24)).join(""), { tone: "faint" }));
  out.push(S(k.slabOf({ x: x - 8.5, y: y - 8.5, w: 17, d: 17, r: 3 }, DIAL_Z - 8, 8, P, 4, 0.6), { tone: "mid" }));
  out.push(D([at([x - 5.5, y - 5.5, DIAL_Z - 8]), at([x + 5.5, y + 5.5, DIAL_Z - 8])], { size: 0.45 }));
  out.push(S(k.cylinder(x, y, DIAL_R, DIAL_Z, DIAL_H, P, 72, 0.9), { tone: "hi", crease: "lo", lit: true }));
  out.push(L(k.knurl(x, y, DIAL_R, DIAL_TOP - 3.8, DIAL_TOP, 96, P, 0.3), { tone: "lo" }));
  out.push(L(k.sideArc(x, y, DIAL_R, DIAL_TOP - 3.8, P, 48), { tone: "faint" }));
  out.push(L(k.ring(x, y, DIAL_R - 2.4, DIAL_TOP, P, 72), { tone: "lo" }));
  const ticks = k.radialTicks(x, y, DIAL_R - 3.2, MAX_DAYS, 5, DIAL_TOP, [1.4, 3.2], P, ARC_FROM, ARC_SPAN);
  out.push(L(ticks.minor, { tone: "lo" }), L(ticks.major, { tone: "hi" }));
  // the red sector: day nought to day one
  const zone = [];
  const span = ARC_SPAN / MAX_DAYS;
  for (let step = 0; step <= 6; step++) {
    const angle = ARC_FROM + (span * step) / 6;
    zone.push(at([x + Math.sin(angle) * (DIAL_R - 6.6), y - Math.cos(angle) * (DIAL_R - 6.6), DIAL_TOP]));
  }
  out.push(L(k.pathOf(zone), { tone: "red", className: "an-red-zone" }));
  const far = ARC_FROM + ARC_SPAN;
  out.push(L(k.lineOnTop([x + Math.sin(far) * (DIAL_R - 7), y - Math.cos(far) * (DIAL_R - 7)], [x + Math.sin(far) * (DIAL_R - 3.4), y - Math.cos(far) * (DIAL_R - 3.4)], DIAL_TOP, P), { tone: "hi" }));
  // the needle, drawn at the demo value of one day; the live script moves it
  out.push(`<path class="iso-line an-needle" data-tone="lit" d="${needlePath(ARC_FROM + ARC_SPAN / MAX_DAYS)}"/>`);
  // crown knob and hub
  out.push(S(k.slabOf({ x: x + DIAL_R - 1, y: y - 2.6, w: 5, d: 5.2, r: 1.2 }, DIAL_Z + 2, 5, P, 3, 0.4), { tone: "mid" }));
  out.push(S(k.cylinder(x + DIAL_R + 4.4, y, 2.8, DIAL_Z + 1.6, 6, P, 24), { tone: "mid" }));
  out.push(L(k.knurl(x + DIAL_R + 4.4, y, 2.8, DIAL_Z + 1.6, DIAL_Z + 7.6, 18, P), { tone: "lo" }));
  out.push(S(k.cylinder(x, y, 3.4, DIAL_TOP, 1.6, P, 24, 0.4), { tone: "mid" }));
  out.push(L(k.ring(x, y, 1.7, DIAL_TOP + 1.6, P, 18), { tone: "lo" }));
  return out.join("");
}

// ---- the drum counter: three digits behind glass, «в наличии» --------------
const DEMO_DIGITS = "017";
function counter() {
  const out = [];
  out.push(S(k.slabOf(COUNTER, 0, COUNTER_H, P, 5, 1.2), { tone: "mid" }));
  out.push(L(k.planOutline(k.insetPlan(COUNTER, 3), COUNTER_H, P, 4), { tone: "faint" }));
  out.push(S(k.cylinder(100, 56, 4.2, COUNTER_H, 3.4, P, 28), { tone: "mid" }));
  out.push(L(k.knurl(100, 56, 4.2, COUNTER_H, COUNTER_H + 3.4, 24, P), { tone: "lo" }));
  out.push(L(k.ring(100, 56, 2, COUNTER_H + 3.4, P, 20), { tone: "lo" }));
  out.push(D([at([64, 50, COUNTER_H]), at([104, 50, COUNTER_H])], { size: 0.45 }));
  out.push(L(k.segment([58, COUNTER_FRONT, 3.6], [110, COUNTER_FRONT, 3.6], P), { tone: "faint" }));
  out.push(S(k.slabOf(BEZEL, 7.4, 22, P, 3, 0.6), { tone: "mid" }));
  const glass = k.sideMatrix([BEZEL.x + 2, GLASS_Y], GLASS_Z, P, "left");
  const cell = GLASS_W / 3;
  const drums = [0, 1, 2]
    .map((index) => `<text class="iso-face-text an-drum" data-tone="lit" data-i="${index}" x="${(cell * (index + 0.5)).toFixed(2)}" y="-4.6" font-size="13" text-anchor="middle">${DEMO_DIGITS[index]}</text>`)
    .join("");
  const dividers = [1, 2]
    .map((index) => `<line class="an-glass-line" x1="${(cell * index).toFixed(2)}" y1="0" x2="${(cell * index).toFixed(2)}" y2="${-GLASS_H}"/>`)
    .join("");
  out.push(`<g transform="${glass}"><rect class="an-glass" x="0" y="${-GLASS_H}" width="${GLASS_W}" height="${GLASS_H}" rx="1.6"/>${drums}${dividers}<line class="an-glass-line" x1="1.6" y1="${-GLASS_H + 3.4}" x2="${GLASS_W - 8}" y2="${-GLASS_H + 3.4}" opacity="0.5"/></g>`);
  return out.join("");
}

// ---- the ticket printer: body, lid, paper slot, paper strip, tear bar ------
function printer() {
  const out = [];
  out.push(S(k.slabOf(PRINTER, 0, PRINTER_H, P, 5, 1), { tone: "mid" }));
  out.push(S(k.slabOf(LID, PRINTER_H, LID_TOP - PRINTER_H, P, 4, 0.8), { tone: "mid" }));
  out.push(L(k.planOutline(k.insetPlan(LID, 2.4), LID_TOP, P, 4), { tone: "faint" }));
  out.push(S(k.slabOf(SLOT, LID_TOP, 0.8, P, 3), { tone: "lo", crease: "none" }));
  out.push(L(k.lineOnTop([SLOT.x + 1.2, SLOT.y + SLOT.d / 2], [SLOT.x + SLOT.w - 1.2, SLOT.y + SLOT.d / 2], LID_TOP + 0.8, P), { tone: "hi" }));
  out.push(L(k.segment([PRINTER.x + 2, PRINTER.y + PRINTER.d, 6], [PRINTER.x + PRINTER.w - 2, PRINTER.y + PRINTER.d, 6], P), { tone: "faint" }));
  out.push(D([at([PRINTER.x + 5, PRINTER.y + PRINTER.d, 14]), at([PRINTER.x + PRINTER.w - 5, PRINTER.y + PRINTER.d, 14])], { size: 0.45 }));
  out.push(L(k.segment([PRINTER.x + PRINTER.w, PRINTER.y + 4, 8], [PRINTER.x + PRINTER.w, PRINTER.y + PRINTER.d - 4, 8], P), { tone: "faint" }));
  return out.join("");
}

function stripPaper(clipId) {
  const quad = [
    [STRIP_CLIP.x, STRIP_CLIP.y],
    [STRIP_CLIP.x + STRIP_CLIP.w, STRIP_CLIP.y],
    [STRIP_CLIP.x + STRIP_CLIP.w, STRIP_CLIP.y + STRIP_CLIP.d],
    [STRIP_CLIP.x, STRIP_CLIP.y + STRIP_CLIP.d],
  ].map(([x, y]) => at([x, y, STRIP_TOP]).map((value) => value.toFixed(2)).join(","));
  const paper = S(k.slabOf(STRIP, STRIP_Z, STRIP_TOP - STRIP_Z, P, 3), { tone: "hi", crease: "lo" });
  const origin = k.topMatrix([STRIP.x + 3, STRIP.y + 4.6], STRIP_TOP, P, "x");
  const rows = TICKET_ROWS.map((text, index) => `<text class="iso-face-text an-ticket" data-tone="${index === 0 ? "hi" : "lo"}" data-row="${index}" transform="${origin}" font-size="4.6" x="0" y="${index * ROW_PITCH}">${text}</text>`).join("");
  return `<defs><clipPath id="${clipId}"><polygon points="${quad.join(" ")}"/></clipPath></defs><g clip-path="url(#${clipId})"><g data-part="strip">${paper}${rows}</g></g>`;
}

function tearBar() {
  const out = [];
  out.push(S(k.slabOf(TEAR, PRINTER_H, LID_TOP + 1.8 - PRINTER_H, P, 3, 0.6), { tone: "mid" }));
  const ticks = k.topTicks(TEAR.x + 3, TEAR.x + TEAR.w - 3, 2.5, 2, TEAR.y + 0.3, LID_TOP + 1.8, [1.1, 1.1], P);
  out.push(L(ticks.minor, { tone: "lo" }));
  out.push(D([at([TEAR.x + 1.6, TEAR.y + 1.2, LID_TOP + 1.8]), at([TEAR.x + TEAR.w - 1.6, TEAR.y + 1.2, LID_TOP + 1.8])], { size: 0.45 }));
  const [tx, ty] = TICK_BTN;
  out.push(S(k.cylinder(tx, ty, 4.8, LID_TOP, 1.8, P, 30, 0.4), { tone: "mid" }));
  out.push(L(k.ring(tx, ty, 5.4, LID_TOP, P, 26), { tone: "lo" }));
  out.push(`<g data-part="btn-tick" data-hit="tick">${[
    S(k.cylinder(tx, ty, 3.6, LID_TOP + 1.8, 3.6, P, 30, 0.7), { tone: "hi", crease: "lo" }),
    L(k.knurl(tx, ty, 3.6, LID_TOP + 3, LID_TOP + 5.4, 22, P, 0.35), { tone: "lo" }),
    L(k.ring(tx, ty, 2, LID_TOP + 5.4, P, 20), { tone: "lo" }),
    D([at([tx, ty, LID_TOP + 5.4])], { size: 0.5, tone: "hi" }),
  ].join("")}</g>`);
  return out.join("");
}

// ---- three chutes under the tear bar: floors and far walls first ----------
function chuteBeds() {
  return CHUTES.map(({ x, y }, index) => {
    const parts = [
      S(k.slabOf({ x, y, w: CHUTE.w, d: CHUTE.d, r: 1 }, 0, 2.4, P, 3, 0.4), { tone: "lo" }),
      S(k.slabOf({ x, y, w: CHUTE.w, d: 1.6, r: 0.5 }, 2.4, 4.6, P, 2), { tone: "mid", crease: "none" }),
      S(k.slabOf({ x, y: y + 1.6, w: 1.6, d: CHUTE.d - 1.6, r: 0.5 }, 2.4, 4.6, P, 2), { tone: "mid", crease: "none" }),
      L(k.lineOnTop([x + 2.6, y + CHUTE.d / 2], [x + CHUTE.w - 2.6, y + CHUTE.d / 2], 2.4, P), { tone: "faint" }),
    ];
    return `<g data-part="chute" data-i="${index}">${parts.join("")}</g>`;
  }).join("");
}

function chuteRims() {
  return CHUTES.map(({ x, y }, index) => {
    const parts = [
      S(k.slabOf({ x: x + CHUTE.w - 1.6, y: y + 1.6, w: 1.6, d: CHUTE.d - 1.6, r: 0.5 }, 2.4, 4.6, P, 2), { tone: "mid", crease: "none" }),
      S(k.slabOf({ x: x + 1.6, y: y + CHUTE.d - 1.6, w: CHUTE.w - 3.2, d: 1.6, r: 0.5 }, 2.4, 3.6, P, 2), { tone: "mid", crease: "none" }),
    ];
    return `<g data-part="rim" data-i="${index}">${parts.join("")}</g>`;
  }).join("");
}

// ---- the torn slip: one small ticket that falls into the active chute ------
function slip() {
  const half = SLIP.w / 2;
  const out = [
    S(k.slabOf({ x: -half, y: -SLIP.d / 2, w: SLIP.w, d: SLIP.d, r: 0.8 }, 0, 0.6, P, 3, 0.3), { tone: "hi", crease: "lo" }),
    L(k.lineOnTop([-half + 1.4, -1.2], [half - 1.4, -1.2], 0.6, P), { tone: "faint" }),
    L(k.lineOnTop([-half + 1.4, 1.4], [half - 4.4, 1.4], 0.6, P), { tone: "faint" }),
  ];
  return `<g data-part="slip" style="opacity:0">${out.join("")}</g>`;
}

// ---- the expiry lamp on its pillar ------------------------------------------
function lamp() {
  const out = [];
  const [x, y] = LAMP;
  out.push(S(k.slabOf(LAMP_BLOCK, 0, 6, P, 3, 0.6), { tone: "mid" }));
  out.push(L(k.ring(x, y, 3.9, 6, P, 24), { tone: "lo" }));
  out.push(S(k.cylinder(x, y, 3.1, 6, 14, P, 26), { tone: "mid", crease: "none" }));
  out.push(L([11, 16].map((z) => k.sideArc(x, y, 3.1, z, P, 18)).join(""), { tone: "faint" }));
  out.push(S(k.cylinder(x, y, 4.1, 20, 2, P, 28, 0.4), { tone: "mid" }));
  out.push(S(k.cylinder(x, y, 3, 22, 3.2, P, 28, 0.8), { tone: "hi", crease: "lo" }));
  const [lx, ly] = at([x, y, 25.2]);
  out.push(`<circle class="an-lamp" data-on cx="${lx.toFixed(2)}" cy="${ly.toFixed(2)}" r="2.5"/>`);
  return out.join("");
}

// ---- the audit spool: a paper roll with its list trailing on the plate -----
function spool() {
  const out = [];
  const [x, y] = SPOOL;
  out.push(S(k.slabOf({ x: x - 13, y: y - 13, w: 26, d: 26, r: 3 }, 0, 3, P, 4, 0.6), { tone: "mid" }));
  out.push(D([[x - 9.5, y - 9.5], [x + 9.5, y - 9.5], [x - 9.5, y + 9.5], [x + 9.5, y + 9.5]].map(([px, py]) => at([px, py, 3])), { size: 0.45 }));
  out.push(S(k.cylinder(x, y, 2.2, 3, 30, P, 24), { tone: "mid", crease: "none" }));
  out.push(S(k.cylinder(x, y, 10, 7, 16, P, 44, 0.5), { tone: "hi", crease: "lo" }));
  out.push(L([9.8, 12.6, 15.4, 18.2].map((z) => k.sideArc(x, y, 10, z, P, 30)).join(""), { tone: "faint" }));
  out.push(S(k.cylinder(x, y, 5.2, 23, 2.4, P, 32, 0.5), { tone: "mid" }));
  out.push(L(k.knurl(x, y, 5.2, 23, 25.4, 30, P, 0.35), { tone: "lo" }));
  out.push(L(k.ring(x, y, 3.4, 25.4, P, 26), { tone: "lo" }));
  out.push(S(k.cylinder(x, y, 2.6, 25.4, 2.6, P, 24, 0.4), { tone: "mid" }));
  out.push(S(k.cylinder(x, y, 5.4, 28, 1.4, P, 28, 0.4), { tone: "hi", crease: "lo" }));
  const tail = { x: 150, y: 13.5, w: 34, d: 6, r: 0.6 };
  out.push(S(k.slabOf(tail, 0, 0.6, P, 3), { tone: "hi", crease: "lo" }));
  out.push(L([15.6, 17.4].map((ty) => k.lineOnTop([152, ty], [180, ty], 0.6, P)).join(""), { tone: "faint" }));
  out.push(k.faceTextSvg(k.topMatrix([152, 18.4], 0.6, P, "x"), "аудит", { size: 4.4, tone: "lo" }));
  return out.join("");
}

// ---- the dial needle, from the tail counterweight to the tip ----------------
function needlePath(angle) {
  const z = DIAL_TOP + 1.1;
  const tip = [DIAL[0] + Math.sin(angle) * (DIAL_R - 4.8), DIAL[1] - Math.cos(angle) * (DIAL_R - 4.8), z];
  const tail = [DIAL[0] - Math.sin(angle) * 3.6, DIAL[1] + Math.cos(angle) * 3.6, z];
  return k.pathOf([at(tail), at(tip)]);
}

// ---- the whole machine, in painter order ------------------------------------
const SVG_BODY = [
  plate(),
  cabinet(),
  gantry(),
  platform(),
  `<path class="iso-line an-laser" data-tone="red" d=""/>`,
  `<g data-part="carriage" data-hit="scan" transform="${k.translateAlong(P, [HOME_X, 0, 0])}">${carriage()}</g>`,
  dial(),
  lamp(),
  printer(),
  stripPaper("an-clip"),
  tearBar(),
  chuteBeds(),
  slip(),
  chuteRims(),
  counter(),
  spool(),
].join("");

const SVG = k.figureSvg({
  width: WIDTH,
  height: HEIGHT,
  className: "an-svg",
  label:
    "Кухонный комбайн учёта: вскрытый шкаф с полками и двенадцатью позициями, над ним рельс со сканером и лазером, " +
    "круглая шкала дней до истечения со стрелкой, счётчик наличия с тремя барабанами, касса тиков с чеком и тремя лотками, " +
    "лампа просрочки и рулон аудита",
  body: SVG_BODY,
});
const SOLIDS = (SVG.match(/class="iso-solid/g) || []).length;
if (SOLIDS < 45) throw new Error(`too few solids: ${SOLIDS}`);

// ---- what the live script needs to know about the geometry ------------------
const DEMO = { inStock: 17, expiring: 3, minDays: 1, gaps: 12 };
const LIVE = {
  dial: { x: DIAL[0], y: DIAL[1], r: DIAL_R, z: DIAL_TOP + 1.1, from: ARC_FROM, span: ARC_SPAN, max: MAX_DAYS },
  scan: { home: HOME_X, stop: SCAN_X, headY: HEAD_Y, headZ: HEAD_Z, piece: [PIECE.x, PIECE.x + PIECE.w], pieceTop: PIECE_TOP, matTop: PLATFORM_TOP, press: 2.2 },
  strip: { feed: ROW_PITCH - 0.6 },
  slip: {
    start: [TEAR.x + TEAR.w / 2, TEAR.y + TEAR.d / 2, LID_TOP + 1.8],
    lands: CHUTES.map(({ x, y }) => [x + CHUTE.w / 2, y + CHUTE.d / 2 + 0.2, 2.4]),
  },
  slots: PRODUCTS.length,
  rows: TICKET_ROWS.length,
};

// ---- the live half: fetch the two files, drive the carriage, the needle ----
const SCRIPT_HEAD = "const P = " + JSON.stringify(P) + ";\nconst DEMO = " + JSON.stringify(DEMO) + ";\nconst LIVE = " + JSON.stringify(LIVE) + ";\n";

const SCRIPT_ONE = `
const stage = document.querySelector(".an-stage");
const svg = stage.querySelector("svg");
const readout = document.querySelector("#an-readout");
const statusEl = stage.querySelector("[data-status]");
const laser = svg.querySelector(".an-laser");
const needle = svg.querySelector(".an-needle");
const carriageEl = svg.querySelector('[data-part="carriage"]');
const stripEl = svg.querySelector('[data-part="strip"]');
const slipEl = svg.querySelector('[data-part="slip"]');
const btnScanEl = svg.querySelector('[data-part="btn-scan"]');
const btnTickEl = svg.querySelector('[data-part="btn-tick"]');
const drums = Array.prototype.slice.call(svg.querySelectorAll(".an-drum"));
const rowsEl = Array.prototype.slice.call(svg.querySelectorAll(".an-ticket"));
const slotsEl = Array.prototype.slice.call(svg.querySelectorAll('[data-part="slot"]'));
const lampEl = svg.querySelector(".an-lamp");
const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

const state = { inStock: DEMO.inStock, expiring: DEMO.expiring, minDays: DEMO.minDays, gaps: DEMO.gaps, demo: true, scanned: 0 };
const scan = { x: LIVE.scan.home, phase: "idle", at: 0, press: 0, hold: 0 };
const tick = { phase: "idle", at: 0, action: 0, press: 0, hold: 0 };
const tour = { wait: 1.4, step: 0 };
let needleAngle = angleFor(DEMO.minDays);
let needleGoal = needleAngle;
let last = 0;
let running = false;
let visible = false;

function clamp(value, lo, hi) { return Math.min(hi, Math.max(lo, value)); }
function ease(p) { return 1 - Math.pow(1 - clamp(p, 0, 1), 3); }
function lerp(a, b, p) { return a + (b - a) * p; }

function plural(n, one, few, many) {
  const ten = n % 10;
  const hundred = n % 100;
  if (ten === 1 && hundred !== 11) return one;
  if (ten >= 2 && ten <= 4 && (hundred < 12 || hundred > 14)) return few;
  return many;
}
function dueText(days) {
  if (days === null || days === undefined) return "нет сроков";
  if (days < 0) { const n = Math.abs(Math.round(days)); return "просрочен " + n + " " + plural(n, "день", "дня", "дней"); }
  const d = Math.max(0, Math.round(days));
  if (d === 0) return "сегодня";
  if (d === 1) return "завтра";
  return "через " + d + " " + plural(d, "день", "дня", "дней");
}
function angleFor(days) {
  if (days === null || days === undefined) return LIVE.dial.from;
  return LIVE.dial.from + (clamp(days, 0, LIVE.dial.max) / LIVE.dial.max) * LIVE.dial.span;
}
function needleAt(angle) {
  const z = LIVE.dial.z;
  const tip = [LIVE.dial.x + Math.sin(angle) * (LIVE.dial.r - 4.8), LIVE.dial.y - Math.cos(angle) * (LIVE.dial.r - 4.8), z];
  const tail = [LIVE.dial.x - Math.sin(angle) * 3.6, LIVE.dial.y + Math.cos(angle) * 3.6, z];
  return pathOf([iso(tail, P), iso(tip, P)]);
}
function paint() {
  const total = state.inStock + state.scanned;
  const digits = String(Math.min(total, 999)).padStart(3, "0");
  drums.forEach((el, index) => { el.textContent = digits[index]; });
  slotsEl.forEach((el, index) => { el.style.display = index < Math.min(total, LIVE.slots) ? "" : "none"; });
  lampEl.toggleAttribute("data-on", state.expiring > 0);
  readout.textContent = "в наличии " + total + " · истекает " + state.expiring + " · ближайший срок: " + dueText(state.minDays) + " · аудит " + state.gaps + (state.demo ? " · демо" : "");
}
function say(text) { statusEl.textContent = text; }
function setRow(active) {
  rowsEl.forEach((el, index) => { el.setAttribute("data-tone", index === active ? "hi" : "lo"); });
}
function busy() {
  return scan.phase !== "idle" || tick.phase !== "idle" || scan.press > 0.02 || tick.press > 0.02 || Math.abs(needleGoal - needleAngle) > 0.0008;
}
function start() {
  if (running || !visible) return;
  running = true;
  last = performance.now();
  requestAnimationFrame(frame);
}
function wake() {
  tour.wait = 3.6;
  tour.step = 0;
}
function triggerScan() {
  if (scan.phase !== "idle") return;
  scan.phase = "go";
  scan.at = 0;
  scan.hold = 0.22;
  say("СКАН: каретка пошла по рельсу");
  start();
}
function triggerTick() {
  if (tick.phase !== "idle") return;
  tick.phase = "feed";
  tick.at = 0;
  tick.hold = 0.22;
  slipEl.style.opacity = "0";
  say("ТИК: печать чека, строка " + (tick.action + 1) + " из " + LIVE.rows);
  start();
}
function pressScan() { wake(); triggerScan(); }
function pressTick() { wake(); triggerTick(); }
`;

const SCRIPT_TWO = `
function placeSlip(f) {
  const from = LIVE.slip.start;
  const to = LIVE.slip.lands[tick.action % LIVE.slip.lands.length];
  const p = ease(f);
  const x = lerp(from[0], to[0], p);
  const y = lerp(from[1], to[1], p);
  const z = lerp(from[2], to[2], p) + Math.sin(Math.PI * clamp(f, 0, 1)) * 3.4;
  slipEl.setAttribute("transform", translateAlong(P, [x, y, z]));
}
function step(dt) {
  scan.hold = Math.max(0, scan.hold - dt);
  tick.hold = Math.max(0, tick.hold - dt);
  scan.press += ((scan.hold > 0 ? 1 : 0) - scan.press) * (1 - Math.exp(-dt / 0.05));
  tick.press += ((tick.hold > 0 ? 1 : 0) - tick.press) * (1 - Math.exp(-dt / 0.05));
  btnScanEl.setAttribute("transform", translateAlong(P, [0, 0, -LIVE.scan.press * scan.press]));
  btnTickEl.setAttribute("transform", translateAlong(P, [0, 0, -1.8 * tick.press]));

  if (scan.phase !== "idle") {
    scan.at += dt;
    const goal = scan.phase === "back" ? LIVE.scan.home : LIVE.scan.stop;
    scan.x = calm ? goal : scan.x + (goal - scan.x) * (1 - Math.exp(-dt / 0.15));
    if (Math.abs(goal - scan.x) < 0.2 || calm) scan.x = goal;
    if (scan.phase === "go" && scan.x === LIVE.scan.stop) {
      scan.phase = "read";
      scan.at = 0;
      say("СКАН: луч читает позицию");
    } else if (scan.phase === "read" && scan.at >= 0.6) {
      scan.phase = "back";
      scan.at = 0;
    } else if (scan.phase === "back" && scan.x === LIVE.scan.home) {
      scan.phase = "idle";
      if (state.scanned < 9) state.scanned += 1;
      paint();
      say("СКАН: позиция снята, в наличии " + (state.inStock + state.scanned));
    }
  }
  carriageEl.setAttribute("transform", translateAlong(P, [scan.x, 0, 0]));
  const reach = (scan.x - LIVE.scan.home) / (LIVE.scan.stop - LIVE.scan.home);
  const beam = clamp(reach / 0.16, 0, 1);
  if (beam > 0.01) {
    const onPiece = scan.x > LIVE.scan.piece[0] && scan.x < LIVE.scan.piece[1];
    const floor = onPiece ? LIVE.scan.pieceTop : LIVE.scan.matTop;
    laser.setAttribute("d", segment([scan.x, LIVE.scan.headY, LIVE.scan.headZ], [scan.x, LIVE.scan.headY, floor], P));
  }
  laser.style.opacity = beam.toFixed(2);

  if (Math.abs(needleGoal - needleAngle) > 0.0008) {
    needleAngle = calm ? needleGoal : needleAngle + (needleGoal - needleAngle) * (1 - Math.exp(-dt / 0.2));
    if (Math.abs(needleGoal - needleAngle) < 0.0008) needleAngle = needleGoal;
    needle.setAttribute("d", needleAt(needleAngle));
  }

  let feed = 0;
  if (tick.phase === "feed") {
    tick.at += dt;
    feed = LIVE.strip.feed * ease(tick.at / 0.24);
    if (tick.at >= 0.24) {
      tick.phase = "tear";
      tick.at = 0;
      slipEl.style.opacity = "1";
      placeSlip(0);
    }
  } else if (tick.phase === "tear") {
    tick.at += dt;
    feed = LIVE.strip.feed * (1 - ease(tick.at / 0.18));
    placeSlip(clamp(tick.at / 0.55, 0, 1));
    if (tick.at >= 0.55) {
      const landed = rowsEl[tick.action].textContent;
      tick.phase = "idle";
      tick.action = (tick.action + 1) % LIVE.rows;
      setRow(tick.action);
      say("ТИК: чек лёг в лоток «" + landed + "»");
    }
  }
  stripEl.setAttribute("transform", translateAlong(P, [0, feed, 0]));

  const idle = scan.phase === "idle" && tick.phase === "idle" && scan.press < 0.05 && tick.press < 0.05;
  if (idle) {
    if (!calm) {
      tour.wait -= dt;
      if (tour.wait <= 0) {
        if (tour.step % 2 === 0) triggerScan(); else triggerTick();
        tour.step += 1;
        tour.wait = 2.9;
      }
    }
  } else {
    tour.wait = Math.max(tour.wait, 2.4);
  }
}
function frame(now) {
  if (!running) return;
  const dt = Math.min(1 / 30, Math.max(0, (now - last) / 1000));
  last = now;
  step(dt);
  if (visible && (!calm || busy())) requestAnimationFrame(frame);
  else running = false;
}
`;

const SCRIPT_THREE = `
async function load() {
  try {
    const answers = await Promise.all([
      fetch("stock.json", { cache: "no-store" }),
      fetch("audit.json", { cache: "no-store" }),
    ]);
    if (!answers[0].ok) throw new Error("stock " + answers[0].status);
    const stock = await answers[0].json();
    if (!Array.isArray(stock)) throw new Error("stock shape");
    let audit = null;
    if (answers[1].ok) { try { audit = await answers[1].json(); } catch (error) { audit = null; } }
    const alive = stock.filter((row) => row && Number(row.a) > 0);
    const dated = stock.filter((row) => row && row.d !== null && row.d !== undefined && Number.isFinite(Number(row.d)));
    state.inStock = alive.length;
    state.expiring = dated.filter((row) => Number(row.d) <= 2).length;
    const days = alive.map((row) => (row.d === null || row.d === undefined ? Infinity : Number(row.d)));
    state.minDays = alive.length && Number.isFinite(Math.min.apply(null, days)) ? Math.min.apply(null, days) : null;
    const ACT = ["name", "group", "days", "expiry"];
    const miss = audit && Array.isArray(audit.missing) ? audit.missing : [];
    state.gaps = miss.filter((row) => Array.isArray(row.what) && row.what.some((w) => ACT.indexOf(w) !== -1)).length;
    state.demo = false;
    say("данные из stock.json и audit.json");
  } catch (error) {
    state.inStock = DEMO.inStock;
    state.expiring = DEMO.expiring;
    state.minDays = DEMO.minDays;
    state.gaps = DEMO.gaps;
    state.demo = true;
    say("файлы не прочитаны, показаны демо-числа");
  }
  needleGoal = angleFor(state.minDays);
  paint();
  start();
}
document.getElementById("an-scan").addEventListener("click", pressScan);
document.getElementById("an-tick").addEventListener("click", pressTick);
svg.addEventListener("click", (event) => {
  const hit = event.target.closest ? event.target.closest("[data-hit]") : null;
  if (!hit) return;
  if (hit.getAttribute("data-hit") === "scan") pressScan(); else pressTick();
});
document.addEventListener("keydown", (event) => {
  if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey) return;
  const tag = event.target && event.target.tagName ? event.target.tagName.toLowerCase() : "";
  if (tag === "input" || tag === "textarea" || tag === "select") return;
  const key = String(event.key).toLowerCase();
  if (key === "s" || key === "ы") pressScan();
  else if (key === "t" || key === "е") pressTick();
  else if (key === "escape") location.href = "wall.html";
});
setRow(tick.action);
paint();
if ("IntersectionObserver" in window) {
  const watcher = new IntersectionObserver((entries) => {
    const entry = entries[entries.length - 1];
    visible = entry.isIntersecting;
    if (visible) start();
  }, { rootMargin: "140px 0px" });
  watcher.observe(stage);
} else {
  visible = true;
  start();
}
load();
`;

const SCRIPT = [kitScript(), SCRIPT_HEAD, SCRIPT_ONE, SCRIPT_TWO, SCRIPT_THREE].join("\n");

// ---- the stage, the plate corners, the compact frame ------------------------
const DEMO_READOUT = "в наличии 17 · истекает 3 · ближайший срок: завтра · аудит 12 · демо";

const STAGE =
  `<div class="an-stage" data-solids="${SOLIDS}">${SVG}` +
  `<div class="an-controls">` +
  `<a class="an-btn an-back" id="an-back" href="wall.html" aria-label="Назад на стену">← Стена</a>` +
  `<button type="button" class="an-btn" id="an-scan">СКАН</button>` +
  `<button type="button" class="an-btn" id="an-tick">ТИК</button>` +
  `<span class="an-sr" role="status" aria-live="polite" data-status></span>` +
  `</div></div>`;

const KEYS = [
  { mark: "raised", label: "объёмная деталь" },
  { mark: "flat", label: "плоскость" },
  { mark: "lit", label: "предмет шкалы" },
  { mark: "red", label: "сектор просрочки" },
  { mark: "dotted", label: "след крепежа" },
];

const CAPTION =
  "Вскрытый шкаф хранит двенадцать позиций, каретка сканера снимает товар с платформы и двигает барабаны счётчика, " +
  "шкала показывает ближайший срок, касса тиков печатает чек и роняет его в один из трёх лотков, лампа загорается, когда сроки на исходе.";

const FRAME_CSS = `
.iso-page{width:min(1010px,100% - 16px);margin:10px auto 12px}
.iso-figure{margin:0}
.iso-plate{padding:30px 18px}
.iso-plate .an-svg{width:auto;height:auto;max-width:100%;max-height:calc(100vh - 156px);margin:0 auto}
.an-stage{position:relative}
.an-controls{display:flex;flex-wrap:wrap;align-items:center;justify-content:center;gap:8px;margin-top:6px}
.an-btn{font:600 11px/1 var(--anatomy-mono);letter-spacing:.1em;color:var(--anatomy-strong);background:var(--anatomy-card);
  border:1px solid var(--anatomy-lo);border-radius:999px;padding:9px 16px;cursor:pointer;
  transition:border-color .2s var(--anatomy-ease),transform .12s var(--anatomy-ease)}
.an-btn:hover{border-color:var(--anatomy-mid)}
.an-btn:active{transform:translateY(1px)}
.an-btn:focus-visible{outline:2px solid var(--anatomy-hi);outline-offset:2px}
.an-btn.an-back{text-decoration:none;display:inline-flex;align-items:center}
.an-sr{position:absolute;width:1px;height:1px;margin:-1px;padding:0;overflow:hidden;clip:rect(0 0 0 0);white-space:nowrap;border:0}
.an-stage svg [data-hit]{cursor:pointer}
.an-lamp{fill:var(--anatomy-red);opacity:.18;transition:opacity .5s var(--anatomy-ease)}
.an-lamp[data-on]{opacity:1}
.an-laser{stroke-width:1.3;opacity:0;pointer-events:none}
.an-needle{stroke-width:1.7;pointer-events:none}
.an-red-zone{stroke-width:2.2;pointer-events:none}
.an-glass{fill:var(--anatomy-shade-0)}
.an-glass-line{stroke:var(--anatomy-lo);stroke-width:.5}
.an-drum{font-weight:600}
.an-ticket{letter-spacing:.02em}
@media (max-height:660px){.iso-legend{display:none}}
@media (max-width:700px){
  .iso-plate{padding:32px 12px 62px}
  .iso-plate-corners{inset:14px 12px}
  .iso-plate-corner[data-corner="hint"]{display:none}
  .iso-plate-corner[data-corner="readout"]{left:0;right:0;text-align:right;white-space:normal}
}
@media (prefers-reduced-motion:reduce){.an-lamp{transition:none}}
`;

const plateHtml = k
  .plateHtml({
    fig: "Fig 1",
    title: "Кухонный комбайн учёта",
    hint: "СКАН: проехать сканером · ТИК: оторвать чек",
    readout: DEMO_READOUT,
    keys: KEYS,
    caption: CAPTION,
    body: STAGE,
  })
  .replace('data-corner="readout" data-readout', 'data-corner="readout" data-readout id="an-readout"');

const page = k
  .pageHtml({
    title: "Анатомия Kitchen Wall",
    theme,
    body: `<style>${FRAME_CSS}</style>${plateHtml}`,
    script: SCRIPT,
  })
  .replace('<html lang="en">', '<html lang="ru">');

const OUT = join(HERE, "..", "www", "anatomy.html");
writeFileSync(OUT, page);
console.log(`www/anatomy.html ${theme}: ${SOLIDS} solids, ${page.length} bytes`);
