// Castle Hunter UI: map + Region menu + Types menu + SQL box.

const API = "";

// Regions: rough bounding boxes [west, south, east, north]. null = no limit.
const REGIONS = [
  { id: "all", name: "All France", bbox: null },
  { id: "idf", name: "Île-de-France", bbox: [1.446, 48.120, 3.559, 49.241] },
  { id: "paris", name: "Paris", bbox: [2.224, 48.815, 2.470, 48.902] },
  { id: "77", name: "Seine-et-Marne", bbox: [2.392, 48.120, 3.559, 49.118] },
  { id: "45", name: "Loiret", bbox: [1.513, 47.483, 3.128, 48.345] },
];

const state = {
  region: REGIONS[0],     // selected region (or a drawn one)
  categories: [],         // [{id, label, color, count}]
  types: new Set(),       // selected category ids (all of them by default)
  yearFrom: null,         // birthday range, both included; null = open
  yearTo: null,
};

// ---------- icons (white glyph on a colored badge) ----------
// 24x24 stroke paths per category
const GLYPHS = {
  castles: '<g fill="#fff" stroke="none"><path d="M2.5 21V4.5h2v2.2h1.6V4.5h2.2V21z"/><path d="M15.7 21V4.5h2.2v2.2h1.6V4.5h2V21z"/><path d="M8 21V9.5h1.7v1.8h1.6V9.5h1.4v1.8h1.6V9.5H16V21z"/></g><path d="M10.2 21v-3.3a1.8 1.8 0 0 1 3.6 0V21z" fill="COLOR" stroke="none"/>',
  caves: '<path d="M5.5 19.5 16 9"/><path d="M10.5 4.2c4-.6 8.4 1.8 9.6 6.6"/><path d="M13.5 6.5l4 4"/>',
  churches: '<path d="M12 3v18"/><path d="M6.5 8.5h11"/>',
  houses: '<path d="M4 11.5 12 4.5l8 7"/><path d="M6.5 10v10h11V10"/><path d="M10.5 20v-5h3v5"/>',
  aqueducts: '<path d="M2.5 6h19"/><path d="M2.5 11h19"/><path d="M3.5 11v9.5M20.5 11v9.5"/><path d="M3.5 20.5a4.25 4.25 0 0 1 8.5 0a4.25 4.25 0 0 1 8.5 0"/><path d="M6 6v5M12 6v5M18 6v5"/>',
  bridges: '<path d="M2.5 9h19"/><path d="M4.5 9v10.5"/><path d="M19.5 9v10.5"/><path d="M8 19.5a4 4 0 0 1 8 0"/><path d="M8 9v4M16 9v4M12 9v2"/>',
  forts: '<path d="M7 20V7h2V4.5h2V7h2V4.5h2V7h2v13z"/><path d="M10.5 20v-3h3v3"/><path d="M11 11h2"/>',
  megaliths: '<path d="M6.5 20V9.5c0-2 1.3-3.5 2.75-3.5S12 7.5 12 9.5V20"/><path d="M14 20v-6.5c0-1.4.9-2.5 2-2.5s2 1.1 2 2.5V20"/><path d="M4 20h16"/>',
  ruins: '<path d="M8 20V8.5l1.8-2 1.6 1.6L13.2 5l1.8 2.2V20"/><path d="M5.5 20h13"/><path d="M11.5 11v6"/>',
  archaeo: '<path d="M12 3.5 16.5 9 12 16.5 7.5 9z"/><path d="M12 16.5V21"/>',
  other: '<circle cx="12" cy="12" r="3.2" fill="#fff"/>',
};

function iconSvg(catId, color, size = 26) {
  // dark symbol on light colors (e.g. yellow), white on the rest
  const ink = isLight(color) ? "#1C1C1C" : "#fff";
  const glyph = (GLYPHS[catId] || GLYPHS.other).replaceAll("#fff", ink).replaceAll("COLOR", color);
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${size}" height="${size}" viewBox="0 0 26 26">` +
    `<circle cx="13" cy="13" r="11.5" fill="${color}" stroke="#fff" stroke-width="1.5"/>` +
    `<g transform="translate(5.5 5.5) scale(0.625)" fill="none" stroke="${ink}" stroke-width="2.6" ` +
    `stroke-linecap="round" stroke-linejoin="round">${glyph}</g></svg>`;
}

function shade(hex, k) {
  const n = parseInt(hex.slice(1), 16);
  const c = [n >> 16, (n >> 8) & 255, n & 255].map((v) => Math.round(v * k));
  return "#" + c.map((v) => v.toString(16).padStart(2, "0")).join("");
}

function isLight(hex) {
  const n = parseInt(hex.slice(1), 16);
  const [r, g, b] = [n >> 16, (n >> 8) & 255, n & 255];
  return (0.299 * r + 0.587 * g + 0.114 * b) / 255 > 0.7;
}

async function addIcons() {
  await Promise.all(state.categories.map(async (c) => {
    const img = new Image(52, 52);
    img.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(iconSvg(c.id, c.color, 52));
    await img.decode();
    if (!map.hasImage("cat-" + c.id)) map.addImage("cat-" + c.id, img, { pixelRatio: 2 });
  }));
}

// ---------- map ----------

const STYLES = {
  light: "https://tiles.openfreemap.org/styles/liberty",
  dark: "https://tiles.openfreemap.org/styles/dark",
};
let theme = "light";
try { theme = localStorage.getItem("theme") === "dark" ? "dark" : "light"; } catch (e) { /* ignore */ }
document.body.classList.toggle("dark", theme === "dark");

const map = new maplibregl.Map({
  container: "map",
  style: STYLES[theme],
  center: [2.35, 48.6],
  zoom: 8,
});
map.addControl(new maplibregl.NavigationControl(), "top-right");
map.addControl(new maplibregl.ScaleControl(), "bottom-right");

// Our layers (places, region outline, satellite) live on top of the basemap style.
// Switching theme loads a new style, which removes them, so they are re-added on
// every "style.load" from the last data we had.
let sitesData = emptyFC();
let regionData = emptyFC();
let satelliteOn = false;
let mapReady = false;

// Satellite = IGN aerial photos (France, very detailed, free / Licence Ouverte).
const SATELLITE_TILES =
  "https://data.geopf.fr/wmts?SERVICE=WMTS&REQUEST=GetTile&VERSION=1.0.0" +
  "&LAYER=ORTHOIMAGERY.ORTHOPHOTOS&STYLE=normal&TILEMATRIXSET=PM" +
  "&TILEMATRIX={z}&TILEROW={y}&TILECOL={x}&FORMAT=image/jpeg";

async function addOverlays() {
  await addIcons();
  if (!map.getSource("satellite")) {
    map.addSource("satellite", {
      type: "raster", tiles: [SATELLITE_TILES], tileSize: 256, maxzoom: 19,
      attribution: "Aerial photos © IGN",
    });
    map.addLayer({ id: "satellite", type: "raster", source: "satellite",
                   layout: { visibility: satelliteOn ? "visible" : "none" } });
  }
  if (!map.getSource("sites")) {
    map.addSource("sites", { type: "geojson", data: sitesData });
    map.addLayer({
      id: "sites",
      type: "symbol",
      source: "sites",
      layout: {
        "icon-image": ["concat", "cat-", ["get", "category"]],
        "icon-size": ["interpolate", ["linear"], ["zoom"], 5, 0.45, 9, 0.7, 13, 0.95, 16, 1.15],
        "icon-allow-overlap": true,
        "icon-ignore-placement": true,
      },
    });
  }
  if (!map.getSource("region")) {
    map.addSource("region", { type: "geojson", data: regionData });
    map.addLayer({
      id: "region",
      type: "line",
      source: "region",
      paint: { "line-color": theme === "dark" ? "#ECECEC" : "#1C1C1C",
               "line-width": 1.5, "line-dasharray": [3, 3] },
    });
  }
}

function setSites(data) {
  sitesData = data;
  map.getSource("sites")?.setData(data);
}

function setRegionShape(data) {
  regionData = data;
  map.getSource("region")?.setData(data);
}

// ---------- basemap switch: map <-> satellite ----------
class BasemapSwitch {
  onAdd(m) {
    this.map = m;
    this.el = document.createElement("div");
    this.el.className = "maplibregl-ctrl maplibregl-ctrl-group basemap-switch";
    this.el.innerHTML = `<button type="button" aria-pressed="false" title="Switch to satellite">Satellite</button>`;
    this.btn = this.el.querySelector("button");
    this.btn.addEventListener("click", () => this.toggle());
    return this.el;
  }
  onRemove() { this.el.remove(); }
  toggle() {
    satelliteOn = !satelliteOn;
    if (this.map.getLayer("satellite")) {
      this.map.setLayoutProperty("satellite", "visibility", satelliteOn ? "visible" : "none");
    }
    this.btn.textContent = satelliteOn ? "Map" : "Satellite";
    this.btn.title = satelliteOn ? "Switch to map" : "Switch to satellite";
    this.btn.setAttribute("aria-pressed", String(satelliteOn));
  }
}
map.addControl(new BasemapSwitch(), "top-right");

// ---------- light / dark theme ----------
const themeBtn = document.getElementById("themeBtn");
const MOON = '<path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z"/>';
const SUN = '<circle cx="12" cy="12" r="4"/><path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4"/>';

function renderThemeButton() {
  const dark = theme === "dark";
  document.getElementById("themeIcon").innerHTML = dark ? SUN : MOON;
  themeBtn.title = dark ? "Light theme" : "Dark theme";
  themeBtn.setAttribute("aria-label", dark ? "Switch to light theme" : "Switch to dark theme");
}

themeBtn.addEventListener("click", () => {
  theme = theme === "dark" ? "light" : "dark";
  try { localStorage.setItem("theme", theme); } catch (e) { /* ignore */ }
  document.body.classList.toggle("dark", theme === "dark");
  renderThemeButton();
  map.setStyle(STYLES[theme], { diff: false }); // full reload -> overlays come back in "style.load"
});
renderThemeButton();

map.on("style.load", () => {
  if (mapReady) addOverlays(); // after a theme switch
});

map.on("load", async () => {
  await loadCategories();
  await addOverlays();
  mapReady = true;

  map.on("click", "sites", (e) => {
    new maplibregl.Popup().setLngLat(e.lngLat).setHTML(popupHtml(e.features[0].properties)).addTo(map);
  });
  map.on("mouseenter", "sites", () => (map.getCanvas().style.cursor = "pointer"));
  map.on("mouseleave", "sites", () => (map.getCanvas().style.cursor = ""));

  loadSites();
});

map.on("moveend", debounce(loadSites, 300));

let controller = null;
let lastRequest = 0;

async function loadSites() {
  if (!mapReady) return;
  const b = map.getBounds();
  let box = [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()];
  if (state.region.bbox) box = intersect(box, state.region.bbox);
  if (!box || state.types.size === 0) {
    setSites(emptyFC());
    renderLegend(0, false);
    return;
  }

  if (controller) controller.abort();
  controller = new AbortController();
  const requestId = ++lastRequest;
  setLegendText("Loading…");
  const all = state.types.size === state.categories.length;
  const params = new URLSearchParams({
    bbox: box.join(","),
    types: all ? "" : [...state.types].join(","),
  });
  if (state.yearFrom !== null) params.set("year_from", state.yearFrom);
  if (state.yearTo !== null) params.set("year_to", state.yearTo);
  try {
    const res = await fetch(`${API}/api/sites?${params}`, { signal: controller.signal });
    const data = await res.json();
    if (requestId !== lastRequest) return; // an older answer arrived late: ignore it
    if (!res.ok) throw new Error(data.detail || res.statusText);
    setSites(data);
    renderLegend(data.total, data.truncated);
  } catch (err) {
    if (err.name !== "AbortError" && requestId === lastRequest) {
      console.error(err);
      setLegendText("Error loading places: " + err.message);
    }
  }
}

// ---------- region menu ----------

const regionBtn = document.getElementById("regionBtn");
const regionMenu = document.getElementById("regionMenu");
const regionList = document.getElementById("regionList");

function renderRegions() {
  regionList.innerHTML = REGIONS.map((r) => `
    <label>
      <input type="radio" name="region" value="${r.id}" ${state.region.id === r.id ? "checked" : ""}>
      <span class="name">${r.name}</span>
    </label>`).join("");
}
regionList.addEventListener("change", (e) => {
  setRegion(REGIONS.find((r) => r.id === e.target.value));
  closeMenus();
});

function setRegion(region) {
  state.region = region;
  document.getElementById("regionLabel").textContent = region.name;
  setRegionShape(region.bbox ? bboxPolygon(region.bbox) : emptyFC());
  if (region.bbox) {
    map.fitBounds([[region.bbox[0], region.bbox[1]], [region.bbox[2], region.bbox[3]]], { padding: 40 });
  } else {
    loadSites();
  }
  renderRegions();
}

// Draw area: click the button, then drag a rectangle on the map.
const drawBtn = document.getElementById("drawBtn");
let drawing = false;

drawBtn.addEventListener("click", () => {
  drawing = true;
  drawBtn.classList.add("active");
  map.getContainer().classList.add("drawing");
  map.dragPan.disable();
  closeMenus();
});

(() => {
  const container = map.getCanvasContainer();
  let start = null;
  let boxEl = null;

  const pos = (e) => {
    const r = container.getBoundingClientRect();
    return new maplibregl.Point(e.clientX - r.left, e.clientY - r.top);
  };

  container.addEventListener("mousedown", (e) => {
    if (!drawing) return;
    e.preventDefault();
    start = pos(e);
    boxEl = document.createElement("div");
    boxEl.className = "draw-box";
    container.appendChild(boxEl);
  });

  window.addEventListener("mousemove", (e) => {
    if (!start) return;
    const p = pos(e);
    Object.assign(boxEl.style, {
      left: Math.min(start.x, p.x) + "px",
      top: Math.min(start.y, p.y) + "px",
      width: Math.abs(p.x - start.x) + "px",
      height: Math.abs(p.y - start.y) + "px",
    });
  });

  window.addEventListener("mouseup", (e) => {
    if (!start) return;
    const a = map.unproject(start);
    const b = map.unproject(pos(e));
    boxEl.remove();
    start = null;
    drawing = false;
    drawBtn.classList.remove("active");
    map.getContainer().classList.remove("drawing");
    map.dragPan.enable();
    const bbox = [Math.min(a.lng, b.lng), Math.min(a.lat, b.lat), Math.max(a.lng, b.lng), Math.max(a.lat, b.lat)];
    if (bbox[2] - bbox[0] < 1e-4 || bbox[3] - bbox[1] < 1e-4) return; // just a click
    setRegion({ id: "drawn", name: "Drawn area", bbox });
  });
})();

// ---------- types menu ----------

const typesBtn = document.getElementById("typesBtn");
const typesMenu = document.getElementById("typesMenu");
const typesList = document.getElementById("typesList");

async function loadCategories() {
  const res = await fetch(`${API}/api/categories`);
  const first = state.categories.length === 0;
  state.categories = await res.json();
  if (first) state.types = new Set(state.categories.map((c) => c.id)); // all selected
  renderTypes();
}

function renderTypes() {
  typesList.innerHTML = state.categories.map((c) => `
    <label>
      <input type="checkbox" value="${c.id}" ${state.types.has(c.id) ? "checked" : ""}>
      ${iconSvg(c.id, c.color, 20)}
      <span class="name">${c.label}</span>
      <span class="count">${c.count.toLocaleString()}</span>
    </label>`).join("");
  const n = state.types.size;
  document.getElementById("typesLabel").textContent =
    n === state.categories.length ? "All" : n === 0 ? "None" : `${n} of ${state.categories.length}`;
}

typesList.addEventListener("change", () => {
  state.types = new Set([...typesList.querySelectorAll("input:checked")].map((i) => i.value));
  renderTypes();
  loadSites();
});

document.getElementById("typesAll").addEventListener("click", () => {
  state.types = new Set(state.categories.map((c) => c.id));
  renderTypes();
  loadSites();
});

document.getElementById("typesNone").addEventListener("click", () => {
  state.types = new Set();
  renderTypes();
  loadSites();
});

// ---------- birthday range ----------
// Only "from": everything born in or after that year. Only "to": everything until that year.
// Places without a known birthday are hidden while a range is set.

const yearFrom = document.getElementById("yearFrom");
const yearTo = document.getElementById("yearTo");
const yearsClear = document.getElementById("yearsClear");

function readYear(input) {
  const v = input.value.trim();
  return v === "" || Number.isNaN(Number(v)) ? null : Math.trunc(Number(v));
}

const applyYears = debounce(() => {
  state.yearFrom = readYear(yearFrom);
  state.yearTo = readYear(yearTo);
  yearsClear.hidden = state.yearFrom === null && state.yearTo === null;
  loadSites();
}, 400);

yearFrom.addEventListener("input", applyYears);
yearTo.addEventListener("input", applyYears);
yearsClear.addEventListener("click", () => {
  yearFrom.value = "";
  yearTo.value = "";
  applyYears();
});

// ---------- menus open / close ----------

function toggleMenu(btn, menu) {
  const open = menu.hidden;
  closeMenus();
  menu.hidden = !open;
  btn.setAttribute("aria-expanded", String(open));
}
function closeMenus() {
  for (const [btn, menu] of [[regionBtn, regionMenu], [typesBtn, typesMenu]]) {
    menu.hidden = true;
    btn.setAttribute("aria-expanded", "false");
  }
}
regionBtn.addEventListener("click", (e) => { e.stopPropagation(); toggleMenu(regionBtn, regionMenu); });
typesBtn.addEventListener("click", (e) => { e.stopPropagation(); toggleMenu(typesBtn, typesMenu); });
for (const m of [regionMenu, typesMenu]) m.addEventListener("click", (e) => e.stopPropagation());
document.addEventListener("click", closeMenus);
document.addEventListener("keydown", (e) => { if (e.key === "Escape") closeMenus(); });

// ---------- SQL ----------

const results = document.getElementById("results");
const resultsInfo = document.getElementById("resultsInfo");
const resultsTable = document.getElementById("resultsTable");

document.getElementById("sqlForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const query = document.getElementById("sqlInput").value.trim();
  if (!query) return;
  results.hidden = false;
  resultsInfo.className = "";
  resultsInfo.textContent = "Running…";
  resultsTable.innerHTML = "";
  try {
    const res = await fetch(`${API}/api/sql`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ query }),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.detail || res.statusText);
    if (data.columns.length) {
      resultsInfo.textContent = `${data.more ? "first 100" : data.rows.length} rows · ${data.ms} ms · map not changed`;
      lastCoords = data.coords || [];
      resultsTable.innerHTML =
        `<thead><tr><th></th>${data.columns.map((c) => `<th>${esc(c)}</th>`).join("")}</tr></thead>` +
        `<tbody>${data.rows.map((r, i) =>
          `<tr><td class="go-cell">${lastCoords[i]
            ? `<button class="go-btn" data-row="${i}" aria-label="Show on map" title="Show on map">${PIN_SVG}</button>` : ""}</td>` +
          `${r.map((v) => `<td title="${esc(fmt(v))}">${esc(fmt(v))}</td>`).join("")}</tr>`).join("")}</tbody>`;
    } else {
      resultsInfo.textContent = `${data.message} · ${data.ms} ms`;
      loadCategories().then(loadSites); // data may have changed
    }
  } catch (err) {
    resultsInfo.className = "error";
    resultsInfo.textContent = err.message;
  }
});

document.getElementById("resultsClose").addEventListener("click", () => (results.hidden = true));

// Navigate to a result row
const PIN_SVG = '<svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M12 21s-6.5-5.6-6.5-11a6.5 6.5 0 0 1 13 0c0 5.4-6.5 11-6.5 11z"/><circle cx="12" cy="10" r="2.3"/></svg>';
let lastCoords = [];
let targetMarker = null;

resultsTable.addEventListener("click", (e) => {
  const btn = e.target.closest(".go-btn");
  if (!btn) return;
  const [lon, lat] = lastCoords[Number(btn.dataset.row)];
  if (targetMarker) targetMarker.remove();
  targetMarker = new maplibregl.Marker({ color: "#1C1C1C" }).setLngLat([lon, lat]).addTo(map);
  // keep the point visible below the results window
  const offsetY = results.hidden ? 0 : results.offsetHeight / 2 + 10;
  map.flyTo({ center: [lon, lat], zoom: Math.max(map.getZoom(), 15), offset: [0, offsetY] });
  for (const tr of resultsTable.querySelectorAll("tr.active")) tr.classList.remove("active");
  btn.closest("tr").classList.add("active");
});

// ---------- legend & popup ----------

function setLegendText(text) {
  document.getElementById("legend").textContent = text;
}

function renderLegend(count, truncated) {
  document.getElementById("legend").textContent =
    `${count.toLocaleString()} places on the map${truncated ? " (zoom in to see all)" : ""}`;
}

function popupHtml(p) {
  const v = (x) => (x === null || x === undefined || x === "null" || x === "" ? null : x);
  const cat = state.categories.find((c) => c.id === p.category);
  const birthday = v(p.start_year) ?? (v(p.start_century) ? centuryLabel(Number(p.start_century)) : null);
  const wd = v(p.wikidata_id);
  const rows = [
    ["name", esc(v(p.name) ?? "—")],
    ["birthday", esc(birthday ?? "—")],
    ["status", esc(v(p.status_today) ?? "—")],
    ["commune", esc(v(p.commune) ?? "—")],
    ["source", esc(p.source)],
    ["wikidata_id", wd ? `<a href="https://www.wikidata.org/wiki/${encodeURIComponent(wd)}" target="_blank" rel="noopener">${esc(wd)}</a>` : "—"],
  ];
  return `
    <div class="popup-head">${cat ? iconSvg(cat.id, cat.color, 22) : ""}<b>${esc(v(p.type) ?? "unknown type")}</b></div>
    <table class="popup-table">${rows.map(([k, val]) => `<tr><th>${k}:</th><td>${val}</td></tr>`).join("")}</table>`;
}

// ---------- helpers ----------

function emptyFC() { return { type: "FeatureCollection", features: [] }; }

function bboxPolygon([w, s, e, n]) {
  return { type: "Feature", geometry: { type: "Polygon", coordinates: [[[w, s], [e, s], [e, n], [w, n], [w, s]]] } };
}

function intersect(a, b) {
  const r = [Math.max(a[0], b[0]), Math.max(a[1], b[1]), Math.min(a[2], b[2]), Math.min(a[3], b[3])];
  return r[0] < r[2] && r[1] < r[3] ? r : null;
}

function centuryLabel(n) {
  const a = Math.abs(n);
  const suf = a % 100 >= 11 && a % 100 <= 13 ? "th" : { 1: "st", 2: "nd", 3: "rd" }[a % 10] || "th";
  return `${a}${suf} c.${n < 0 ? " BC" : ""}`;
}

function fmt(v) {
  if (v === null || v === undefined) return "NULL";
  return typeof v === "object" ? JSON.stringify(v) : String(v);
}

function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}

function debounce(fn, ms) {
  let t;
  return (...args) => { clearTimeout(t); t = setTimeout(() => fn(...args), ms); };
}

renderRegions();
