// Small helpers for all pages. Text from the server is only ever added as text, never as HTML.

export function el(tag, props = {}, ...children) {
  const node = document.createElement(tag);
  for (const [name, value] of Object.entries(props)) {
    if (name in node) node[name] = value;
    else node.setAttribute(name, value);
  }
  node.append(...children.filter((child) => child !== null && child !== undefined));
  return node;
}

export function icon(name) {
  const node = svg("svg", { class: "icon", "aria-hidden": "true" });
  node.append(svg("use", { href: `icons.svg#${name}` }));
  return node;
}

export async function showHealth() {
  const line = document.getElementById("health");
  let up = false;
  try {
    up = (await getJson("healthz")).model_ready;
  } catch {
    // Shown as not running.
  }
  line.className = `health ${up ? "up" : "down"}`;
  line.textContent = up ? "Model running on this computer" : "Model is not running";
}

export async function getJson(url, options) {
  let response;
  try {
    response = await fetch(url, options);
  } catch (error) {
    throw new Error(error.name === "TimeoutError" ? "The server took too long to reply." : "The server cannot be reached.");
  }
  const body = await response.json().catch(() => null);
  if (!response.ok || body === null) throw new Error(body?.detail ?? "The server could not handle that.");
  return body;
}

export const percent = (share, digits = 0) => `${(100 * share).toFixed(digits)}%`;

export const amount = (value) =>
  Math.abs(value) >= 1e6
    ? new Intl.NumberFormat("en", { notation: "compact", maximumFractionDigits: 1 }).format(value)
    : new Intl.NumberFormat("en", { maximumFractionDigits: 2 }).format(value);

const isNumber = (value) => typeof value === "number";
// The exact value stays in the cell's title when decimals are cut.
const cellText = (value) => (Number.isInteger(value) || !isNumber(value) ? String(value) : String(+value.toFixed(4)));

export function table(columns, rows, name) {
  const numeric = columns.map((_, i) => rows.some((row) => isNumber(row[i])) && rows.every((row) => row[i] === null || isNumber(row[i])));
  const cell = (value, i) => {
    if (value === null) return el("td", { className: "null" }, "null");
    const text = cellText(value);
    const node = el("td", { className: numeric[i] ? "number" : "" }, text);
    if (text !== String(value)) node.title = String(value);
    return node;
  };
  return el("div", { className: "table", tabIndex: 0, role: "region", "aria-label": name },
    el("table", {},
      el("thead", {}, el("tr", {}, ...columns.map((column, i) => el("th", { scope: "col", className: numeric[i] ? "number" : "" }, column)))),
      el("tbody", {}, ...rows.map((row) => el("tr", {}, ...row.map(cell))))));
}

// Bars that share one zero line, so negative values grow to the left of it.
export function barChart(labels, values, name) {
  const low = Math.min(0, ...values);
  const span = Math.max(0, ...values) - low || 1;
  return el("ul", { className: "bars", "aria-label": name }, ...labels.map((label, i) => {
    const bar = el("span", { className: values[i] < 0 ? "bar-fill negative" : "bar-fill" });
    bar.style.left = `${(100 * (Math.min(0, values[i]) - low)) / span}%`;
    bar.style.width = `${(100 * Math.abs(values[i])) / span}%`;
    return el("li", {},
      el("span", { className: "bar-label", title: label }, label),
      el("span", { className: "track", "aria-hidden": "true" }, bar),
      el("span", { className: "bar-value" }, amount(values[i])));
  }));
}

function svg(tag, attributes, text) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [name, value] of Object.entries(attributes)) node.setAttribute(name, value);
  if (text !== undefined) node.textContent = text;
  return node;
}

function niceTicks(low, high) {
  const rough = (high - low || 1) / 4;
  const power = 10 ** Math.floor(Math.log10(rough));
  const step = [1, 2, 2.5, 5, 10].map((n) => n * power).find((n) => n >= rough);
  const ticks = [];
  for (let i = Math.floor(low / step + 1e-9); i * step < high + step * 0.999; i++) ticks.push(i * step);
  return ticks;
}

// `series` is a list of {name, values}. `mark` is an optional {index, text} for a dashed line.
export function lineChart(labels, series, { name, format = amount, mark } = {}) {
  const box = el("div", { className: "line-chart", role: "img", "aria-label": name });
  const tip = el("div", { className: "tip", hidden: true });
  const all = series.flatMap((line) => line.values).filter((value) => value !== null);
  const ticks = niceTicks(Math.min(0, ...all), Math.max(0, ...all));
  const height = 260;

  function draw() {
    const width = box.clientWidth;
    if (!width) return;
    const inside = { left: 8 + 7 * Math.max(...ticks.map((tick) => format(tick).length)), right: width - 16, top: 28, bottom: height - 28 };
    const x = (i) => inside.left + ((inside.right - inside.left) * i) / Math.max(1, labels.length - 1);
    const y = (value) => inside.bottom - ((inside.bottom - inside.top) * (value - ticks[0])) / (ticks.at(-1) - ticks[0]);
    const chart = svg("svg", { width, height, "aria-hidden": "true" });

    for (const tick of ticks) {
      chart.append(
        svg("line", { class: tick === 0 ? "axis" : "grid", x1: inside.left, x2: inside.right, y1: y(tick), y2: y(tick) }),
        svg("text", { x: inside.left - 8, y: y(tick) + 4, "text-anchor": "end" }, format(tick)));
    }
    const longest = Math.max(...labels.map((label) => label.length));
    const every = Math.ceil((labels.length * (longest * 7 + 16)) / (inside.right - inside.left));
    labels.forEach((label, i) => {
      if (i % every === 0) chart.append(svg("text", { x: x(i), y: height - 8, "text-anchor": i === 0 && longest > 3 ? "start" : "middle" }, label));
    });
    if (mark) {
      chart.append(
        svg("line", { class: "mark-line", x1: x(mark.index), x2: x(mark.index), y1: inside.top - 8, y2: inside.bottom }),
        svg("text", { x: x(mark.index) - 8, y: inside.top - 12, "text-anchor": "end" }, mark.text));
    }
    series.forEach((line, number) => {
      const points = line.values.map((value, i) => [x(i), value === null ? null : y(value)]).filter((point) => point[1] !== null);
      chart.append(svg("polyline", { class: `line series-${number + 1}`, points: points.map((point) => point.join()).join(" ") }));
    });
    const cursor = svg("line", { class: "cursor", y1: inside.top, y2: inside.bottom, visibility: "hidden" });
    chart.append(cursor);

    chart.addEventListener("pointermove", (event) => {
      const at = event.clientX - chart.getBoundingClientRect().left;
      const i = Math.min(labels.length - 1, Math.max(0, Math.round(((at - inside.left) / (inside.right - inside.left)) * (labels.length - 1))));
      cursor.setAttribute("x1", x(i));
      cursor.setAttribute("x2", x(i));
      cursor.setAttribute("visibility", "visible");
      tip.replaceChildren(el("span", {}, labels[i]), ...series.map((line, number) =>
        el("span", { className: `key series-${number + 1}` }, el("strong", {}, line.values[i] === null ? "none" : format(line.values[i])), line.name ? ` ${line.name}` : "")));
      tip.hidden = false;
      tip.style.left = `${Math.max(0, Math.min(x(i) + 12, width - tip.offsetWidth))}px`;
    });
    chart.addEventListener("pointerleave", () => {
      cursor.setAttribute("visibility", "hidden");
      tip.hidden = true;
    });
    box.replaceChildren(chart, tip);
  }
  let drawn = 0;
  new ResizeObserver(() => {
    if (box.clientWidth !== drawn) {
      drawn = box.clientWidth;
      draw();
    }
  }).observe(box);
  return box;
}
