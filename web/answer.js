// Shows a reply from the API: the outcome with its votes, the result, and the nine queries.
import { barChart, el, icon, lineChart, percent, table } from "./shared.js";

const letter = (group) => String.fromCharCode(65 + group);
const WHY_IT_FAILED = {
  error: "Database error",
  rejected: "Not allowed or not valid SQL",
  timeout: "Took too long",
  too_large: "Result too large",
};
const SQL_PARTS = /('(?:[^']|'')*')|\b(SELECT|DISTINCT|FROM|INNER|LEFT|JOIN|ON|AS|WHERE|AND|OR|NOT|IN|IS|NULL|LIKE|BETWEEN|GROUP BY|ORDER BY|HAVING|LIMIT|ASC|DESC|CASE|WHEN|THEN|ELSE|END|UNION|WITH|COUNT|SUM|AVG|MIN|MAX|CAST)\b/gi;

export function sqlCode(sql) {
  const parts = [];
  let end = 0;
  for (const match of sql.matchAll(SQL_PARTS)) {
    parts.push(sql.slice(end, match.index), el("span", { className: match[1] ? "text" : "keyword" }, match[0]));
    end = match.index + match[0].length;
  }
  return el("code", {}, ...parts, sql.slice(end));
}

const mark = (group) => el("span", { className: `mark ${group === 0 ? "top-group" : group === null ? "none" : ""}` }, group === null ? "×" : letter(group));

// Queries with the same result share a letter, and a cross did not run.
export function marks(groups) {
  const failed = groups.filter((group) => group === null).length;
  const counts = Map.groupBy(groups.filter((group) => group !== null), (group) => group);
  const summary = [...counts].sort(([a], [b]) => a - b).map(([group, list]) => `${list.length} got result ${letter(group)}`);
  if (failed) summary.push(`${failed} did not run`);
  const order = (group) => (group === null ? Infinity : group);
  return el("div", { className: "marks", role: "img", "aria-label": summary.join(", ") }, ...[...groups].sort((a, b) => order(a) - order(b)).map(mark));
}

export const groupsOf = (reply) => [...reply.attempts.map((attempt) => attempt.group), ...Array(reply.planned - reply.attempts.length).fill(null)];

export function verdict(kind, title, text) {
  const name = { answered: "check", declined: "alert", failed: "cross", waiting: "database" }[kind];
  return el("div", { className: `verdict ${kind}` }, icon(name), el("div", {}, el("strong", {}, title), el("p", {}, ...[text].flat())));
}

export function verdictOf(reply) {
  if (reply.status === "answered") return verdict("answered", "High confidence", `Answers with this many votes are right about ${percent(reply.confidence)} of the time.`);
  if (reply.status === "declined") return verdict("declined", "No answer, not sure enough", `${reply.votes_needed} of ${reply.planned} queries must agree. The best guess would be right only about ${percent(reply.confidence)} of the time.`);
  return verdict("failed", "No answer, the queries failed", reply.attempts.length ? `None of the ${reply.attempts.length} queries ran.` : "Time ran out before the first query was written.");
}

export const tally = (reply) => el("div", { className: "tally" },
  el("p", { className: "figure" }, String(reply.votes), el("small", {}, ` of ${reply.planned}`)),
  el("p", { className: "quiet" }, reply.votes ? "queries agree" : "queries ran"));

export function code(sql) {
  const words = el("span", {}, "Copy");
  const copy = el("button", { type: "button", className: "plain" }, icon("copy"), words);
  copy.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(sql);
      words.textContent = "Copied";
    } catch {
      words.textContent = "Select the text to copy it";
    }
    setTimeout(() => (words.textContent = "Copy"), 2000);
  });
  return el("div", { className: "sql" },
    el("div", { className: "sql-top" }, el("span", {}, "SQLite, read-only"), copy),
    el("pre", { tabIndex: 0, "aria-label": "SQL" }, sqlCode(sql)));
}

function rowsNote({ rows, row_count: count }) {
  const all = count.toLocaleString("en");
  return el("p", { className: "quiet" }, rows.length < count ? `Showing the first ${rows.length} of ${all} rows` : `${all} ${count === 1 ? "row" : "rows"}`);
}

export function resultTable(result) {
  const { columns, rows, row_count: count } = result;
  if (count === 0) return [el("p", { className: "note" }, "The query ran and found no matching rows.")];
  if (count === 1 && columns.length === 1 && rows[0][0] !== null && String(rows[0][0]).length < 60) {
    return [el("p", { className: "quiet" }, columns[0]), el("p", { className: "single" }, typeof rows[0][0] === "number" ? rows[0][0].toLocaleString("en", { maximumFractionDigits: 4 }) : rows[0][0])];
  }
  return [table(columns, rows, "Result"), rowsNote(result)];
}

function chartOf({ columns, rows, row_count: count }, chart) {
  if (!chart || count !== rows.length) return null;
  const labels = rows.map((row) => String(row[chart.label]));
  const values = rows.map((row) => row[chart.value]);
  if (!values.every((value) => typeof value === "number")) return null;
  const name = `${columns[chart.value]} by ${columns[chart.label]}`;
  return el("figure", {}, el("figcaption", {}, name),
    chart.type === "line" ? lineChart(labels, [{ name: "", values }], { name }) : barChart(labels, values, name));
}

// Without `ran`, show only what the model wrote and not what came of it.
export function attemptsList(reply, ran = true) {
  // Attempts with the same SQL also have the same result, so show them together.
  const same = Map.groupBy(reply.attempts.keys(), (i) => reply.attempts[i].sql ?? `no SQL ${i}`);
  const groups = [...same.values()].sort((a, b) => (reply.attempts[a[0]].group ?? 99) - (reply.attempts[b[0]].group ?? 99));
  return el("ol", { className: "attempts" }, ...groups.map((numbers, first) => {
    const attempt = reply.attempts[numbers[0]];
    const name = numbers.length === reply.planned ? `All ${reply.planned} queries` : `${numbers.length > 1 ? "Queries" : "Query"} ${numbers.map((i) => i + 1).join(", ")}`;
    const failed = attempt.status !== "ok";
    const outcome = failed ? WHY_IT_FAILED[attempt.status] : `${attempt.rows.toLocaleString("en")} ${attempt.rows === 1 ? "row" : "rows"}`;
    return el("li", {}, el("details", { open: !ran && first === 0 },
      el("summary", {}, ran ? mark(attempt.group) : null, el("span", {}, el("b", {}, name), ran ? el("span", { className: "quiet" }, ` ${outcome}`) : null)),
      el("div", { className: "inside" },
        ran && failed ? el("p", {}, attempt.message) : null,
        attempt.plan ? el("p", { className: "quiet plan" }, attempt.plan) : null,
        attempt.sql ? el("pre", { tabIndex: 0, "aria-label": name }, sqlCode(attempt.sql)) : null)));
  }));
}

export function queriesCard(reply) {
  const missing = reply.planned - reply.attempts.length;
  return el("section", { className: "card queries", "aria-label": "The queries" },
    el("header", { className: "card-top" }, el("h3", {}, `The ${reply.attempts.length} queries`), icon("table")),
    el("p", { className: "quiet" }, "Same letter, same result. The votes can differ when you ask again, because the model writes with some randomness."),
    missing || reply.out_of_time ? el("p", { className: "quiet" }, "Time ran out before every query was finished. Unfinished ones count as disagreeing.") : null,
    attemptsList(reply));
}

const option = (reply, i) => el("section", { className: "option", "aria-label": `Result ${letter(i)}` },
  el("h4", {}, mark(i), `${reply.alternatives[i].votes} of ${reply.planned} queries`),
  ...resultTable(reply.alternatives[i].result),
  el("details", {}, el("summary", {}, "SQL"), code(reply.alternatives[i].sql)));

let made = 0;
function tabs(pages) {
  if (pages.length === 1) return [el("div", { className: "panel" }, ...pages[0][1].filter(Boolean))];
  const id = `tabs-${++made}`;
  const panels = pages.map(([, content], i) => el("div", { className: "panel", role: "tabpanel", id: `${id}-${i}`, hidden: i > 0, "aria-labelledby": `${id}-tab-${i}` }, ...content.filter(Boolean)));
  const buttons = pages.map(([name], i) => el("button", { type: "button", role: "tab", id: `${id}-tab-${i}`, "aria-controls": `${id}-${i}`, "aria-selected": String(i === 0), tabIndex: i ? -1 : 0 }, name));
  const list = el("div", { className: "tabs", role: "tablist", "aria-label": "Result" }, ...buttons);
  const select = (chosen) => buttons.forEach((button, i) => {
    button.setAttribute("aria-selected", String(i === chosen));
    button.tabIndex = i === chosen ? 0 : -1;
    panels[i].hidden = i !== chosen;
  });
  buttons.forEach((button, i) => button.addEventListener("click", () => select(i)));
  list.addEventListener("keydown", (event) => {
    const move = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
    if (!move) return;
    event.preventDefault();
    const next = (buttons.indexOf(document.activeElement) + move + buttons.length) % buttons.length;
    select(next);
    buttons[next].focus();
  });
  return [list, ...panels];
}

export function resultTabs(reply) {
  if (reply.status === "answered") {
    const chart = chartOf(reply.result, reply.chart);
    return tabs([...(chart ? [["Chart", [chart]]] : []), [chart ? "Table" : "Result", resultTable(reply.result)], ["SQL", [code(reply.sql)]]]);
  }
  if (reply.status === "declined") {
    return tabs([["Closest readings", [
      el("h3", {}, "How the queries read your question"),
      el("p", { className: "quiet" }, "Try naming the column or value you mean, or add a hint."),
      ...reply.alternatives.map((_, i) => option(reply, i)),
    ]]]);
  }
  const reasons = [...new Set(reply.attempts.map((attempt) => attempt.message))].slice(0, 3);
  return tabs([["What went wrong", [
    el("h3", {}, "What went wrong"),
    el("ul", { className: "reasons" }, ...reasons.map((reason) => el("li", {}, reason))),
    el("p", { className: "quiet" }, "Try asking in different words, or check the tables below to see what this database holds."),
  ]]]);
}
