// A small version of the warehouse simulator's idea: robots share aisles that only hold a few of them at a time.
// Each robot plans with Dijkstra. "aware" routing adds a cost for every robot already in an aisle or queueing for it.
// No DOM in here, so the same code draws the picture, measures the two strategies and runs in the tests.

// Two halves joined by a short middle aisle, with longer ways round at the top and bottom.
export const NODES = [
  [6, 10], [6, 30], [6, 50], [22, 6], [24, 22], [24, 38], [22, 54], [41, 30],
  [59, 30], [76, 22], [76, 38], [78, 6], [78, 54], [94, 10], [94, 30], [94, 50], [50, 7], [50, 53],
];
const AISLES = [
  [0, 1], [1, 2], [0, 3], [1, 4], [1, 5], [2, 6], [3, 4], [4, 5], [5, 6], [4, 7], [5, 7], [7, 8], [8, 9], [8, 10],
  [9, 10], [9, 11], [10, 12], [9, 14], [10, 14], [11, 13], [12, 15], [13, 14], [14, 15], [3, 16], [16, 11], [6, 17], [17, 12],
  [7, 16], [8, 17],
];
const DOCKS = [0, 1, 2, 13, 14, 15];            // robots carry goods from one side to the other
export const SPEED = 9;                          // units per second
const ROOM = 18;                                 // aisle length one robot needs, so most aisles hold one per direction
const PENALTY = 1.6;                             // extra seconds expected per robot already in the way

export const EDGES = AISLES.map(([a, b]) => {
  const length = Math.hypot(NODES[a][0] - NODES[b][0], NODES[a][1] - NODES[b][1]);
  return { a, b, length, capacity: Math.max(1, Math.floor(length / ROOM)) };
});
const NEXT = NODES.map((_, n) => EDGES.flatMap((e, i) => (e.a === n ? [[i, e.b]] : e.b === n ? [[i, e.a]] : [])));

// Small seeded generator (mulberry32): the same seed gives both strategies exactly the same orders.
function random(seed) {
  let s = seed >>> 0;
  return () => {
    s = (s + 0x6D2B79F5) >>> 0;
    let t = Math.imul(s ^ (s >>> 15), 1 | s);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

export function createSim({ robots = 21, seed = 7, aware = false } = {}) {
  // lanes[edge][direction]: robots driving in it, and robots waiting at its entrance
  const inside = EDGES.map(() => [0, 0]), queued = EDGES.map(() => [0, 0]);
  const lane = (edge, from) => (EDGES[edge].a === from ? 0 : 1);
  const sim = { aware, time: 0, trips: 0, waited: 0, robots: [], load };

  const pick = (rng, side) => { const half = DOCKS.length / 2; return DOCKS[(side ? half : 0) + Math.floor(rng() * half)]; };
  for (let i = 0; i < robots; i++) {
    const rng = random(seed * 1000 + i), side = i % 2, at = pick(rng, side);
    sim.robots.push({ id: i, rng, side: 1 - side, at, goal: pick(rng, 1 - side), edge: -1, from: at, to: at, done: 0, want: -1, wantLane: 0, plan: rng() * 2, waiting: false });
  }

  function load(edge) {
    const e = EDGES[edge];
    return Math.max(inside[edge][0] + queued[edge][0], inside[edge][1] + queued[edge][1]) / e.capacity;
  }

  function firstAisle(robot) {
    const cost = NODES.map(() => Infinity), first = NODES.map(() => -1), open = new Set([robot.at]);
    cost[robot.at] = 0;
    while (open.size) {
      let n = -1;
      for (const k of open) if (n < 0 || cost[k] < cost[n]) n = k;
      open.delete(n);
      if (n === robot.goal) break;
      for (const [i, m] of NEXT[n]) {
        const d = lane(i, n);
        const self = robot.want === i && robot.wantLane === d ? 1 : 0;      // do not run away from your own queue
        const crowd = sim.aware ? PENALTY * (inside[i][d] + queued[i][d] - self) : 0;
        const c = cost[n] + EDGES[i].length / SPEED + crowd;
        if (c < cost[m]) { cost[m] = c; first[m] = n === robot.at ? i : first[n]; open.add(m); }
      }
    }
    return first[robot.goal];
  }

  function leaveQueue(r) { if (r.want >= 0) { queued[r.want][r.wantLane]--; r.want = -1; } }

  sim.step = dt => {
    sim.time += dt;
    for (const r of sim.robots) {
      if (r.edge >= 0) {                                   // driving
        r.done += (SPEED * dt) / EDGES[r.edge].length;
        if (r.done < 1) continue;
        inside[r.edge][lane(r.edge, r.from)]--;
        r.edge = -1; r.at = r.to; r.plan = 0; r.waiting = false;
        if (r.at === r.goal) { sim.trips++; r.side = 1 - r.side; r.goal = pick(r.rng, r.side); r.plan = 0.6; }   // unloading
        continue;
      }
      r.plan -= dt;
      if (r.plan <= 0) {                                   // at a junction: choose, and think again twice a second
        const i = firstAisle(r), d = lane(i, r.at);
        if (i !== r.want || d !== r.wantLane) { leaveQueue(r); r.want = i; r.wantLane = d; queued[i][d]++; }
        r.plan = 0.5;
      }
      if (r.want >= 0 && inside[r.want][r.wantLane] < EDGES[r.want].capacity) {
        const i = r.want, e = EDGES[i];
        leaveQueue(r); inside[i][lane(i, r.at)]++;
        r.edge = i; r.from = r.at; r.to = e.a === r.at ? e.b : e.a; r.done = 0; r.waiting = false;
      } else if (r.want >= 0) { r.waiting = true; sim.waited += dt; }
    }
  };
  return sim;
}

/** Average seconds a robot waits per delivery, and deliveries made, over the same orders with each strategy. */
export function compare({ seconds = 600, seed = 7, robots = 21 } = {}) {
  const run = aware => {
    const sim = createSim({ robots, seed, aware });
    for (let i = 0; i < seconds * 10; i++) sim.step(0.1);
    return { wait: sim.waited / Math.max(1, sim.trips), trips: sim.trips };
  };
  return { shortest: run(false), aware: run(true) };
}
