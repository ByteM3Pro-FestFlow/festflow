// Checks of what a stand's sensor unit sees (`ui/unitview.js`); needs no server.
//
//   node tools/unit_scene_check.mjs
//
// Plays the scene for several lines and checks what the unit could and could not read:
// the radar never reports more than three people and only inside its fan, the laser
// reads the person at the counter or nothing, the head of the line leaves at the
// stand's pace, and the same sensor shows the same thing on every run.

import { UNIT, UnitScene, standLine } from "../src/festflow_sim/ui/unitview.js";

const problems = [];
function check(cond, msg) {
  console.log(cond ? "ok  " : "FAIL", msg);
  if (!cond) problems.push(msg);
}

const EDGE = Math.tan((UNIT.radarHalfFovDeg * Math.PI) / 180);

/** Play `seconds` of a line, a frame every 50 ms, and gather what the unit read. */
function play(seed, line, seconds, scene = new UnitScene(seed), t0 = 1000) {
  if (scene.t === null) scene.reset(t0, line);
  const start = scene.t;
  const out = { scene, frames: 0, maxTargets: 0, outside: 0, atCounter: 0, badLaser: 0, moving: 0, log: [] };
  for (let t = start + 0.05; t <= start + seconds + 1e-9; t += 0.05) {
    scene.advance(t, line);
    const f = scene.frame();
    out.frames += 1;
    out.maxTargets = Math.max(out.maxTargets, f.targets.length);
    for (const p of f.targets) {
      if (!(p.y > 0 && p.y <= UNIT.radarRangeMM && Math.abs(p.x) <= EDGE * p.y + 1)) out.outside += 1;
      if (p.s !== 0) out.moving += 1;
    }
    if (f.mm < UNIT.spot) out.atCounter += 1;
    const nearest = Math.min(UNIT.noTargetMM, ...scene.people.map((p) => Math.round(p.y)));
    if (f.mm !== UNIT.noTargetMM && f.mm !== nearest) out.badLaser += 1;
    if (f.mm !== UNIT.noTargetMM && f.mm >= UNIT.laserRangeMM) out.badLaser += 1;
    out.log.push(`${f.mm}:${f.targets.map((p) => `${p.x},${p.y},${p.s}`).join(";")}`);
  }
  return out;
}

// A bar with a long line: 3 service points, 40 s each.
const bar = standLine(88, 3, 40, true);
check(Math.abs(bar.pace - 40 / 3) < 1e-9, "a long line moves one person every service_s / servers");
let r = play("senzor-bar-1", bar, 600);
check(r.maxTargets === UNIT.radarTargets, `the radar reports at most three people of a long line (max ${r.maxTargets})`);
check(r.outside === 0, "every radar target is inside the ±60° fan, up to 6 m");
check(r.badLaser === 0, "the laser reads the nearest person in line, or nothing");
check(r.atCounter / r.frames > 0.8, `someone stands at the counter most of the time (${Math.round((100 * r.atCounter) / r.frames)}%)`);
check(r.moving > 0, "people who step up are seen moving");
const expected = 600 / bar.pace;
check(Math.abs(r.scene.served - expected) <= expected * 0.2, `the head of the line leaves at the stand's pace (${r.scene.served} in 10 min, about ${Math.round(expected)} expected)`);
check(r.scene.people.length <= 6, "at most six people fit in the counted zone");

// The same sensor, the same view; another sensor, another one.
const again = play("senzor-bar-1", bar, 600);
check(again.log.join("|") === r.log.join("|"), "the same sensor shows the same thing on every run");
const other = play("senzor-bar-2", bar, 600);
check(other.log.join("|") !== r.log.join("|"), "two sensors do not show the same people");

// Nobody in line.
r = play("senzor-bar-1", standLine(0, 3, 40, true), 120);
check(r.maxTargets === 0 && r.atCounter === 0, "an empty line: no radar target, the laser sees nothing");

// Two people at a stand with three service points: each is served for the whole service time.
const two = standLine(2, 3, 40, true);
check(Math.abs(two.pace - 20) < 1e-9, "with fewer people than service points, the pace follows the people");
r = play("senzor-food-4", two, 300);
check(r.maxTargets <= 3 && r.scene.people.length <= 2, "a line of two never shows more than two people waiting");

// The stand closes: everyone walks off and nobody comes.
const closing = play("senzor-bar-7", bar, 60);
r = play("senzor-bar-7", standLine(88, 3, 40, false), 30, closing.scene);
check(r.scene.people.length === 0 && r.scene.frame().targets.length === 0 && r.scene.frame().mm === UNIT.noTargetMM, "a closed stand: the line is gone");

// The clock jumps (a +10 min step, a new run): the scene follows without replaying it all.
const jump = new UnitScene("senzor-bar-9");
jump.reset(5000, bar);
jump.advance(5600, bar);
check(Math.abs(jump.t - 5600) < 0.06, "a long jump of the clock lands on the new second");
jump.advance(100, bar);
check(jump.t === 100 && jump.people.length === 6, "a clock that went back (a new run) starts the scene again");

if (problems.length) {
  console.error(`\n${problems.length} problem(s)`);
  process.exit(1);
}
console.log("\nall good");
