const clamp = (value, low, high) => Math.min(high, Math.max(low, value));
const elevation = (x, z) => .065 * Math.cos(2.4 * x + .8 * z) + .045 * Math.sin(3 * z - x);
const surface = (x, z) => [x, elevation(x, z), z];
const terrain = [];
const structures = [];
const strata = [];
const corners = [[-1, -1], [1, -1], [1, 1], [-1, 1]];

function face(mesh, points, fill) {
  const center = [0, 0, 0];
  for (const point of points) {
    for (let axis = 0; axis < 3; axis++) center[axis] += point[axis] / points.length;
  }
  mesh.push({ points, center, fill });
}

// A solid earth block with visible soil horizons along its two camera-facing edges.
for (const [from, to] of [[corners[1], corners[2]], [corners[2], corners[3]]]) {
  for (let i = 0; i < 28; i++) {
    const edge = (t, depth) => {
      const x = from[0] + (to[0] - from[0]) * t;
      const z = from[1] + (to[1] - from[1]) * t;
      return [x, elevation(x, z) * (1 - depth * 2) - depth, z];
    };
    const depths = [0, .026, .105, .13, .23, .265];
    const colors = from === corners[1]
      ? ["#637342", "#735740", "#927558", "#735c48", "#695443"]
      : ["#829351", "#957453", "#ad906d", "#92795f", "#826a55"];
    colors.forEach((color, j) => face(strata, [
      edge(i / 28, depths[j]), edge((i + 1) / 28, depths[j]),
      edge((i + 1) / 28, depths[j + 1]), edge(i / 28, depths[j + 1]),
    ], color));
  }
}

// Map rectangular crop strips onto gently curved plots, leaving unplanted access lanes.
function plot(x0, z0, x1, z1, bands, across, palette, lane = .014) {
  function vertex(u, v) {
    const x = x0 + lane + u * (x1 - x0 - 2 * lane);
    const z = z0 + lane + v * (z1 - z0 - 2 * lane);
    const bend = Math.sin(Math.PI * u) * Math.sin(Math.PI * v) * .075;
    return surface(x + (across ? 0 : bend), z + (across ? bend : 0));
  }
  for (let row = 0; row < bands; row++) {
    for (let col = 0; col < 8; col++) {
      const point = (a, b) => across ? vertex(b / 8, a / bands) : vertex(a / bands, b / 8);
      face(terrain, [point(row, col), point(row + 1, col), point(row + 1, col + 1), point(row, col + 1)], palette[row % palette.length]);
    }
  }
}
plot(-1, -1, 1, 1, 10, false, ["#c6b18a"], 0);
const soilFaces = terrain.splice(0);
plot(-1, -1, -.18, -.12, 30, true, ["#94aa54", "#abc46a", "#819849"]);
plot(-.18, -1, .52, -.12, 30, false, ["#caad5e", "#dfc67d", "#bfa458"]);
plot(.52, -1, 1, -.12, 20, false, ["#829752", "#92a85e"]);
plot(-1, -.12, .14, .48, 24, true, ["#466c43", "#608050", "#799651"]);
plot(.14, -.12, 1, 1, 34, false, ["#92a44e", "#b4be69", "#a7b75c", "#748d43"]);
plot(-1, .48, -.36, 1, 20, false, ["#ae8c54", "#c8a66a"]);
plot(-.36, .48, .14, 1, 1, true, ["#b9b27b"]);

function barn(x, z) {
  const y = elevation(x, z);
  const base = [[-.14, -.08], [.14, -.08], [.14, .08], [-.14, .08]];
  const ring = h => base.map(([dx, dz]) => [x + dx, y + h, z + dz]);
  const bottom = ring(0), top = ring(.11);
  const ridge = [[x - .14, y + .19, z], [x + .14, y + .19, z]];
  face(structures, [bottom[1], bottom[2], top[2], ridge[1], top[1]], "#dbd2ae");
  face(structures, [bottom[2], bottom[3], top[3], top[2]], "#ece0ba");
  face(structures, [top[0], top[1], ridge[1], ridge[0]], "#a75e43");
  face(structures, [top[2], top[3], ridge[0], ridge[1]], "#c78057");
  const facade = (offset, height) => [x + offset, y + height, z + .081];
  face(structures, [facade(-.025, 0), facade(.025, 0), facade(.025, .071), facade(-.025, .071)], "#63593e");
  for (const left of [-.103, .069]) {
    face(structures, [facade(left, .05), facade(left + .034, .05), facade(left + .034, .081), facade(left, .081)], "#748171");
  }
}
barn(-.12, .73);

function tree(x, z, size) {
  const y = elevation(x, z);
  face(structures, [[x - .009, y, z], [x + .009, y, z], [x + .009, y + size, z], [x - .009, y + size, z]], "#75684a");
  const ring = Array.from({ length: 7 }, (_, n) => {
    const a = n * Math.PI * 2 / 7;
    return [x + size * .56 * Math.cos(a), y + size * .73, z + size * .56 * Math.sin(a)];
  });
  const colors = ["#5d8448", "#769452", "#8aa65e", "#709250", "#507943", "#486e43", "#537846"];
  ring.forEach((p, n) => {
    const next = ring[(n + 1) % ring.length];
    face(structures, [p, next, [x, y + size * 1.55, z]], colors[n]);
    face(structures, [p, next, [x, y + size * .36, z]], "#43673f");
  });
}
for (let i = 0; i < 10; i++) tree(-.91 + i * .102, -.123, .081 + .018 * Math.sin(i * 5));
for (let i = 0; i < 6; i++) tree(.526, -.91 + i * .14, .108 + .017 * Math.cos(i));
tree(-.31, .89, .14);
tree(-.29, .57, .11);

const overlay = [];
const greens = ["#c79f45", "#d3bc4c", "#b1c653", "#8cbf63", "#57a666", "#38886a"];
for (let i = 0; i < 12; i++) {
  for (let j = 0; j < 12; j++) {
    const point = (a, b) => [-.96 + a * .16, .35, -.96 + b * .16];
    const index = clamp(Math.round(2.6 + 1.5 * Math.sin(i * .59) + Math.cos(j * .52 + i * .2)), 0, 5);
    face(overlay, [point(i, j), point(i + 1, j), point(i + 1, j + 1), point(i, j + 1)], greens[index]);
  }
}

const moistureColors = ["#b68d54", "#c1b578", "#91b79a", "#61a99f", "#3e9098", "#276e82"];
const moisture = terrain.map(({ points, center: [x, , z] }) => {
  const wetness = .5 + .3 * Math.sin(x * 3 + z) + .2 * Math.cos(z * 4);
  return { points, fill: moistureColors[Math.round(wetness * (moistureColors.length - 1))] };
});

// Show the missing pixels on the parcel and the cloud that obscures them.
const cloud = [], maskedPixels = [];
for (const [x, z, radius] of [[-.48, -.4, .28], [-.17, -.34, .34], [.12, -.26, .23]]) {
  const rim = Array.from({ length: 10 }, (_, i) => {
    const a = i * Math.PI / 5;
    return [x + radius * Math.cos(a), .40, z + radius * .75 * Math.sin(a)];
  });
  rim.forEach((point, i) => {
    const next = rim[(i + 1) % rim.length];
    face(cloud, [point, next, [x, .40 + radius * .55, z]], i < 5 ? "#edf1eb" : "#fafbf6");
    face(cloud, [point, next, [x, .34, z]], "#bccac5");
  });
}
for (let i = -6; i < 3; i++) {
  for (let j = -5; j < 0; j++) {
    const x = i * .13, z = j * .13;
    if (((x + .19) / .67) ** 2 + ((z + .34) / .29) ** 2 > 1) continue;
    face(maskedPixels, [surface(x, z), surface(x + .12, z), surface(x + .12, z + .12), surface(x, z + .12)], "#536666");
  }
}

const seasonStages = [
  { label: "06 Oct · Emergence", colors: ["#ad8c61", "#b4a26b", "#a89b61"] },
  { label: "31 Oct · Peak canopy", colors: ["#497246", "#73904e", "#57844a"] },
  { label: "25 Nov · Senescence", colors: ["#b19653", "#ccae69", "#a88c57"] },
];
const sampleRain = [0, 0, 3, 12, 7, 2, 0];
const seasonMeshes = seasonStages.map(stage => terrain.map(({ points }, i) =>
  ({ points, fill: stage.colors[Math.floor(i / 8) % stage.colors.length] })
));
const irrigationMesh = terrain.map(({ points, center: [x] }, i) => ({
  points,
  fill: (x < .14 ? ["#ba9c66", "#c8af77"] : ["#60865b", "#76986c"])[Math.floor(i / 8) % 2],
}));

function render(ctx, progress, w, h, panels) {
  const weight = chapter => Math.max(0, 1 - Math.abs(progress - chapter));
  const atlas = weight(9), report = weight(11);
  const seasonPhase = clamp((progress - 5.5) * 2, 0, 2);
  const day = clamp(Math.floor((progress - 9.5) * 7), 0, 6);
  let caption = "";
  switch (Math.round(progress)) {
    case 6: caption = `Sample sequence · ${seasonStages[Math.round(seasonPhase)].label}`; break;
    case 7: caption = "Sample NDVI · Solid: field / dashed: reference"; break;
    case 8: caption = "Solapur chickpea · Ochre: rainfed / green: irrigated"; break;
    case 9: caption = "36 district centers · Sowing rule coverage"; break;
    case 10: caption = `Illustrated day ${day + 1} of 7 · ${sampleRain[day]} mm of rain`; break;
  }
  panels.caption.textContent = caption;
  panels.districts.style.opacity = atlas;
  panels.districts.style.transform = `scale(${1.24 - .24 * atlas})`;
  panels.sheet.style.opacity = report;
  panels.sheet.style.transform = `translate(-50%, -50%) perspective(700px) rotateX(${(1 - report) * 48}deg)`;
  // Keep both visible soil faces towards the camera throughout the orbit.
  const angle = progress <= 5 ? .59 + progress * .14 : 1.29 - .10 * (progress - 5);
  const tilt = (.50 + .26 * Math.sin(progress * Math.PI / 3)) * (1 - report) + 1.5 * report;
  const ca = Math.cos(angle), sa = Math.sin(angle);
  const ct = Math.cos(tilt), st = Math.sin(tilt);
  const scale = Math.min(w * .328, h * .44) * (1 - .90 * atlas - .78 * report);
  const depth = ([x, y, z]) => (x * sa + z * ca) * ct + y * st;
  const project = ([x, y, z]) => [
    w * .5 + (x * ca - z * sa) * scale,
    h * .51 + ((x * sa + z * ca) * st - y * ct) * scale,
  ];
  function polygon(points, fill) {
    ctx.beginPath();
    points.forEach((p, i) => {
      const [x, y] = project(p);
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.closePath();
    ctx.fillStyle = fill;
    ctx.fill();
    ctx.strokeStyle = fill;
    ctx.lineWidth = .55;
    ctx.stroke();
  }
  const draw = mesh => mesh.forEach(f => polygon(f.points, f.fill));
  function line(points, color, width) {
    ctx.beginPath();
    points.forEach((p, i) => {
      const [x, y] = project(p);
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.strokeStyle = color;
    ctx.lineWidth = width;
    ctx.stroke();
  }
  ctx.clearRect(0, 0, w, h);
  if (atlas >= 1) return;
  ctx.save();
  ctx.globalAlpha = 1 - atlas;
  ctx.save();
  ctx.translate(w * .5, h * .55 + .42 * scale);
  ctx.scale(1, .35);
  const shadow = ctx.createRadialGradient(0, 0, 0, 0, 0, scale * 1.35);
  shadow.addColorStop(0, "#31482b46");
  shadow.addColorStop(1, "#31482b00");
  ctx.fillStyle = shadow;
  ctx.fillRect(-scale * 1.35, -scale * 1.35, scale * 2.7, scale * 2.7);
  ctx.restore();
  draw(strata);
  draw(soilFaces);
  draw(terrain);
  if (weight(6) > 0) {
    const early = Math.floor(seasonPhase), late = Math.ceil(seasonPhase);
    ctx.globalAlpha = weight(6);
    draw(seasonMeshes[early]);
    if (late !== early) {
      ctx.globalAlpha *= seasonPhase - early;
      draw(seasonMeshes[late]);
    }
    ctx.globalAlpha = 1;
  }
  if (weight(8) > 0) {
    ctx.globalAlpha = weight(8);
    draw(irrigationMesh);
    // Fill the header channel and its branches across the irrigated plot.
    line([surface(.19, -.09), surface(.19, .93)], "#377e86", 3);
    for (let i = 0; i < 5; i++) {
      const z = .03 + i * .20;
      line([surface(.19, z), surface(.19 + .75 * weight(8), z)], "#72bab8", 2);
    }
    ctx.globalAlpha = 1 - atlas;
  }
  if (weight(3) > 0) {
    ctx.globalAlpha = weight(3) * .88;
    draw(moisture);
    ctx.globalAlpha = 1;
  }
  if (weight(4) > 0) {
    ctx.globalAlpha = weight(4) * .78;
    draw(maskedPixels);
    ctx.globalAlpha = 1;
  }
  structures.sort((a, b) => depth(a.center) - depth(b.center));
  ctx.globalAlpha = (1 - atlas) * (1 - report);
  draw(structures);
  if (report > 0) {
    ctx.globalAlpha = report;
    line([...corners, corners[0]].map(([x, z]) => surface(x, z)), "#214d37", 2);
  }
  ctx.globalAlpha = 1;

  // Raise the observation plane as the reader enters the satellite chapter.
  const vigor = weight(1);
  if (vigor > .001) {
    ctx.save();
    ctx.translate(0, (1 - vigor) * .2 * scale);
    ctx.globalAlpha = vigor * .64;
    draw(overlay);
    ctx.restore();
  }
  if (weight(2) > 0) {
    ctx.save();
    ctx.globalAlpha = weight(2);
    ctx.beginPath();
    corners.forEach(([x, z], i) => {
      const [px, py] = project([x, elevation(x, z) + .04, z]);
      if (i === 0) ctx.moveTo(px, py);
      else ctx.lineTo(px, py);
    });
    ctx.closePath();
    ctx.strokeStyle = "#254f36";
    ctx.setLineDash([5, 4]);
    ctx.lineWidth = 1.6;
    ctx.stroke();
    for (const [x, z] of corners) {
      const [px, py] = project([x, elevation(x, z) + .04, z]);
      ctx.fillStyle = "#f6f5ed";
      ctx.beginPath();
      ctx.arc(px, py, 3.5, 0, Math.PI * 2);
      ctx.fill();
      ctx.setLineDash([]);
      ctx.stroke();
    }
    ctx.restore();
  }
  if (weight(4) > 0) {
    ctx.save();
    ctx.translate((1 - weight(4)) * scale * .33, 0);
    ctx.globalAlpha = weight(4);
    cloud.sort((a, b) => depth(a.center) - depth(b.center));
    draw(cloud);
    ctx.restore();
  }
  if (weight(5) > 0) {
    ctx.save();
    ctx.globalAlpha = weight(5);
    for (const [x, z] of [[-.64, -.62], [.68, -.38], [.46, .62]]) {
      const y = elevation(x, z);
      const tip = [x, y + .43 * weight(5), z];
      ctx.beginPath();
      ctx.moveTo(...project([x, y, z]));
      ctx.lineTo(...project(tip));
      ctx.lineWidth = 2;
      ctx.strokeStyle = "#74452c";
      ctx.stroke();
      polygon([tip, [x, tip[1] - .14, z], [x + .20, tip[1] - .06, z]], "#d47b3e");
    }
    ctx.restore();
  }
  if (weight(7) > 0) {
    ctx.save();
    ctx.globalAlpha = weight(7);
    // This upright plot rises from the field. Height is NDVI; time runs left to right.
    const plotPoint = (t, ndvi) => [-.55 + t, .12 + ndvi * weight(7), .82 - 1.64 * t];
    polygon([plotPoint(0, 0), plotPoint(1, 0), plotPoint(1, 1), plotPoint(0, 1)], "#f6f5e9");
    for (const y of [.25, .5, .75]) line([plotPoint(0, y), plotPoint(1, y)], "#d4dbcd", 1);
    ctx.setLineDash([5, 4]);
    line([.16, .47, .79, .52, .24].map((v, i) => plotPoint(i / 4, v)), "#9b733b", 2);
    ctx.setLineDash([]);
    const readings = [.21, .42, .69, .61, .32].map((v, i) => plotPoint(i / 4, v));
    line(readings, "#25745d", 2.5);
    for (const p of readings) {
      ctx.beginPath();
      ctx.arc(...project(p), 3, 0, Math.PI * 2);
      ctx.fillStyle = "#25745d";
      ctx.fill();
    }
    ctx.restore();
  }
  if (weight(10) > 0) {
    ctx.save();
    ctx.globalAlpha = weight(10);
    const sun = project([-.53, .66, -.16 - day * .08]);
    ctx.beginPath();
    ctx.arc(...sun, .13 * scale, 0, Math.PI * 2);
    ctx.fillStyle = "#dfab52";
    ctx.fill();
    if (sampleRain[day] > 0) {
      cloud.sort((a, b) => depth(a.center) - depth(b.center));
      draw(cloud);
      for (let i = 0; i < sampleRain[day] + 3; i++) {
        const x = -.65 + (i * .23) % .94, z = -.56 + (i * .13) % .45;
        const y = .1 + ((progress * 3 + i * .17) % .20);
        line([[x, y, z], [x - .025, y - .08, z]], "#478ba0", 2);
      }
    }
    ctx.restore();
  }
  ctx.restore();
}

export default function mountTour({ parentElement: root, data }) {
  const canvas = root.querySelector("canvas");
  const ctx = canvas.getContext("2d");
  const panels = {
    caption: root.querySelector(".scene-caption"),
    districts: root.querySelector(".district-scene"),
    sheet: root.querySelector(".report-sheet"),
  };
  const sections = [...root.querySelectorAll(".chapters section")];
  const header = root.querySelector("header");
  const tour = root.querySelector(".tour");
  const sectionLinks = [...header.querySelectorAll('.tour-links a[href^="#"]')];
  const spreads = [...root.querySelectorAll(".spread")];
  const readout = root.querySelector("#layer");
  const reducedMotion = matchMedia("(prefers-reduced-motion: reduce)");
  const scroller = root.host.closest('[data-testid="stMain"]') || window;
  let pending = 0;
  let lastFrame = "";
  function update() {
    pending = 0;
    const margin = parseFloat(getComputedStyle(sections[0]).scrollMarginTop);
    let progress = 0;
    for (const section of sections.slice(0, -1)) {
      const bounds = section.getBoundingClientRect();
      progress += clamp((margin - bounds.top) / bounds.height, 0, 1);
    }
    const chapter = Math.round(progress);
    readout.textContent = `${String(chapter + 1).padStart(2, "0")} / ${sections[chapter].dataset.layer}`;
    const inStory = sections[0].getBoundingClientRect().top <= margin + 1 &&
      sections.at(-1).getBoundingClientRect().bottom > margin;
    const spreadStart = parseFloat(getComputedStyle(spreads[0]).scrollMarginTop) + 1;
    const current = inStory ? sections[chapter] : spreads.find(section => {
      const bounds = section.getBoundingClientRect();
      return bounds.top <= spreadStart && bounds.bottom > spreadStart;
    });
    sectionLinks.forEach(link => {
      if (current && link.hash === `#${current.id}`) link.setAttribute("aria-current", "location");
      else link.removeAttribute("aria-current");
    });
    if (!ctx) return;
    const { width, height } = canvas.getBoundingClientRect();
    const ratio = Math.min(devicePixelRatio || 1, 2);
    const position = reducedMotion.matches ? chapter : progress;
    const frame = [width, height, ratio, position].join(":");
    if (lastFrame === frame) return;
    lastFrame = frame;
    if (canvas.width !== Math.round(width * ratio) || canvas.height !== Math.round(height * ratio)) {
      canvas.width = Math.round(width * ratio);
      canvas.height = Math.round(height * ratio);
    }
    ctx.setTransform(ratio, 0, 0, ratio, 0, 0);
    render(ctx, position, width, height, panels);
  }
  function schedule() {
    if (!pending) pending = requestAnimationFrame(update);
  }
  // Keep real destinations on the links for copy-link and open-in-new-tab.
  for (const [view, label] of Object.entries(data.workflows)) {
    const url = new URL(location.href);
    url.searchParams.set("view", view);
    if (data.workspaceKey) url.searchParams.set("ws", data.workspaceKey);
    url.hash = "";
    root.querySelectorAll(`a[data-view="${label}"]`).forEach(link => { link.href = url.href; });
  }
  root.querySelector('[data-page="team"]').href = data.teamUrl;

  let entryObserver;
  function goTo(id, route, animate = false) {
    entryObserver?.disconnect();
    function scroll() {
      const target = id === "workspace" ? document.getElementById(id) : root.getElementById(id);
      if (!target) return false;
      target.tabIndex = -1;
      target.focus({ preventScroll: true });
      target.scrollIntoView({ behavior: animate && !reducedMotion.matches ? "smooth" : "instant" });
      if (route) canvas.dataset.route = route;
      return true;
    }
    if (!scroll() && id === "workspace") {
      entryObserver = new MutationObserver(() => { if (scroll()) entryObserver.disconnect(); });
      entryObserver.observe(document.body, { childList: true, subtree: true });
    }
  }
  function followLocation() {
    const url = new URL(location.href);
    const view = url.searchParams.get("view");
    const fragment = url.hash.slice(1);
    const workspaceEntry = Object.hasOwn(data.workflows, view) || (!view && url.searchParams.has("ws"));
    const destination = fragment || (view === "coverage" ? "atlas" : workspaceEntry ? "workspace" : "plan");
    // Streamlit calls mount again on widget reruns; keep the user's scroll position.
    const route = JSON.stringify([view, destination]);
    if (canvas.dataset.route !== route) {
      if (!canvas.dataset.route && !view && !fragment && !workspaceEntry) canvas.dataset.route = route;
      else goTo(destination, route);
    }
  }
  function navigate(event) {
    const link = event.target.closest("a");
    if (!link || !isPrimaryClick(event)) return;
    link.closest("[popover]")?.hidePopover();
    if (!link.dataset.page && !link.dataset.view && !link.getAttribute("href").startsWith("#")) return;
    if (link.dataset.page || (link.dataset.view && link.search !== location.search)) {
      visitAppPage(event, link);
    } else {
      event.preventDefault();
      const id = link.hash.slice(1) || "workspace";
      if (location.hash !== `#${id}`) history.pushState(history.state, "", `#${id}`);
      goTo(id, JSON.stringify([new URLSearchParams(location.search).get("view"), id]), id !== "workspace");
    }
  }
  root.addEventListener("click", navigate);
  scroller.addEventListener("scroll", schedule, { passive: true });
  function resize() {
    tour.style.setProperty("--nav-height", `${header.offsetHeight}px`);
    schedule();
  }
  const observer = new ResizeObserver(resize);
  observer.observe(header);
  observer.observe(canvas);
  reducedMotion.addEventListener("change", schedule);
  resize();

  window.addEventListener("hashchange", followLocation);
  window.addEventListener("popstate", followLocation);
  followLocation();
  return () => {
    cancelAnimationFrame(pending);
    entryObserver?.disconnect();
    observer.disconnect();
    root.removeEventListener("click", navigate);
    window.removeEventListener("hashchange", followLocation);
    window.removeEventListener("popstate", followLocation);
    reducedMotion.removeEventListener("change", schedule);
    scroller.removeEventListener("scroll", schedule);
  };
}
