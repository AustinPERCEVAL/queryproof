import { barChart, el, getJson, lineChart, percent, table } from "./shared.js";

const $ = (id) => document.getElementById(id);
const QUERIES = 9;
const letter = (group) => String.fromCharCode(65 + group);
const WHY_IT_FAILED = {
  error: "Database error",
  rejected: "Not allowed or not valid SQL",
  timeout: "Took too long",
  too_large: "Result too large",
};
let databases = [];

// The nine marks: queries with the same result share a letter, and a cross did not run.
function marks(groups) {
  const failed = groups.filter((group) => group === null).length;
  const counts = Map.groupBy(groups.filter((group) => group !== null), (group) => group);
  const summary = [...counts].sort(([a], [b]) => a - b).map(([group, list]) => `${list.length} got result ${letter(group)}`);
  if (failed) summary.push(`${failed} did not run`);
  const order = (group) => (group === null ? Infinity : group);
  return el("div", { className: "marks", role: "img", "aria-label": summary.join(", ") },
    ...[...groups].sort((a, b) => order(a) - order(b)).map((group) =>
      el("span", { className: group === 0 ? "mark top-group" : "mark" }, group === null ? "×" : letter(group))));
}

function waitingMarks() {
  return el("div", { className: "marks", "aria-hidden": "true" }, ...Array.from({ length: QUERIES }, () => el("span", { className: "mark" })));
}

function code(sql, title) {
  const copy = el("button", { type: "button", className: "plain" }, "Copy");
  copy.addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(sql);
      copy.textContent = "Copied";
    } catch {
      copy.textContent = "Select the text to copy it";
    }
    setTimeout(() => (copy.textContent = "Copy"), 2000);
  });
  return el("div", { className: "sql" },
    el("div", { className: "sql-top" }, el("h3", {}, title), copy),
    el("pre", { tabIndex: 0, "aria-label": title }, el("code", {}, sql)));
}

function resultView(result, chart) {
  const { columns, rows, row_count: count } = result;
  if (count === 0) return [el("p", { className: "note" }, "The query ran and found no matching rows.")];
  const parts = [];
  if (chart) {
    const labels = rows.map((row) => String(row[chart.label]));
    const values = rows.map((row) => row[chart.value]);
    const name = `${columns[chart.value]} by ${columns[chart.label]}`;
    if (count === rows.length && values.every((value) => typeof value === "number")) {
      parts.push(el("figure", {}, el("figcaption", {}, name),
        chart.type === "line" ? lineChart(labels, [{ name: "", values }], { name }) : barChart(labels, values, name)));
    }
  }
  parts.push(table(columns, rows, "Result"));
  const all = count.toLocaleString("en");
  parts.push(el("p", { className: "quiet" }, rows.length < count ? `Showing the first ${rows.length} of ${all} rows` : `${all} ${count === 1 ? "row" : "rows"}`));
  return parts;
}

function attemptsView(reply) {
  // Attempts with the same SQL also have the same result, so show them together.
  const same = Map.groupBy(reply.attempts.keys(), (i) => reply.attempts[i].sql ?? `no SQL ${i}`);
  const items = [...same.values()].map((numbers) => {
    const attempt = reply.attempts[numbers[0]];
    const name = `${numbers.length > 1 ? "Queries" : "Query"} ${numbers.map((i) => i + 1).join(", ")}`;
    const outcome = attempt.status === "ok"
      ? `Result ${letter(attempt.group)}, ${attempt.rows.toLocaleString("en")} ${attempt.rows === 1 ? "row" : "rows"}`
      : `${WHY_IT_FAILED[attempt.status]}: ${attempt.message}`;
    return el("li", {},
      el("p", {}, el("strong", {}, name), ` ${outcome}`),
      attempt.plan ? el("p", { className: "quiet plan" }, attempt.plan) : null,
      attempt.sql ? el("pre", { tabIndex: 0, "aria-label": name }, el("code", {}, attempt.sql)) : null);
  });
  const missing = reply.planned - reply.attempts.length;
  return el("details", { className: "how" },
    el("summary", {}, "How this was answered"),
    el("p", {}, `The model wrote ${reply.attempts.length} queries in ${reply.total_seconds.toFixed(1)} seconds. Each one ran with read-only access, so nothing in the database can change. `
      + `Queries with the same result share a letter, and ${reply.votes_needed} of ${reply.planned} must agree before you get an answer. Asking again can give a different count, because the model writes the queries with some randomness.`),
    missing || reply.out_of_time ? el("p", {}, "Time ran out before every query was finished. Unfinished queries count as disagreeing.") : null,
    el("ol", { className: "attempts" }, ...items));
}

const groupsOf = (reply) => [...reply.attempts.map((attempt) => attempt.group), ...Array(reply.planned - reply.attempts.length).fill(null)];

function answered(reply) {
  return [
    el("p", { className: "verdict" }, el("strong", {}, "High confidence"), ` ${reply.votes} of ${reply.planned} queries agree. Answers like this are right about ${percent(reply.confidence)} of the time.`),
    ...resultView(reply.result, reply.chart),
    code(reply.sql, "SQL"),
  ];
}

function declined(reply) {
  return [
    el("p", { className: "verdict declined" }, el("strong", {}, "No answer, not sure enough"), ` At most ${reply.votes} of ${reply.planned} queries agree, and ${reply.votes_needed} are needed. The best guess below would be right only about ${percent(reply.confidence)} of the time.`),
    el("p", {}, "Try naming the column or value you mean, or add a hint. These are the closest readings of your question:"),
    ...reply.alternatives.map((option, i) =>
      el("section", { className: "option", "aria-label": `Result ${letter(i)}` },
        el("h3", {}, `Result ${letter(i)}, from ${option.votes} of ${reply.planned} queries`),
        ...resultView(option.result, null),
        el("details", {}, el("summary", {}, "SQL"), el("pre", { tabIndex: 0, "aria-label": "SQL" }, el("code", {}, option.sql))))),
  ];
}

function failed(reply) {
  const reasons = [...new Set(reply.attempts.map((attempt) => attempt.message))].slice(0, 3);
  return [
    el("p", { className: "verdict failed" }, el("strong", {}, "No answer, the queries failed"), reply.attempts.length ? ` None of the ${reply.attempts.length} queries ran.` : " Time ran out before the first query was written."),
    el("ul", { className: "reasons" }, ...reasons.map((reason) => el("li", {}, reason))),
    el("p", {}, "Try asking in different words, or check the tables and columns to see what this database holds."),
  ];
}

const VIEWS = { answered, declined, failed };
const SPOKEN = { answered: "Answer ready", declined: "No answer, not sure enough", failed: "No answer, the queries failed" };

async function ask() {
  const send = $("send");
  if (send.disabled || !$("form").reportValidity()) return;
  const body = { database: $("database").value, question: $("question").value, hint: $("hint").value };
  const title = databases.find((database) => database.id === body.database).title;
  const asked = () => el("h2", { className: "asked" }, body.question.trim(), el("span", { className: "quiet" }, title));
  const clock = el("span", {}, "0 s");
  const started = performance.now();
  const timer = setInterval(() => (clock.textContent = `${Math.floor((performance.now() - started) / 1000)} s`), 1000);
  send.disabled = true;
  $("status").textContent = "Working on it";
  $("answer").replaceChildren(asked(), waitingMarks(), el("p", { className: "verdict waiting" }, `Writing ${QUERIES} queries and comparing their results `, clock));
  $("answer").scrollIntoView({ block: "start" });
  try {
    const reply = await getJson("api/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(300_000),
    });
    $("answer").replaceChildren(asked(), marks(groupsOf(reply)), ...VIEWS[reply.status](reply), attemptsView(reply));
    $("answer").scrollIntoView({ block: "start" }); // The page was too short for this until now.
    $("status").textContent = SPOKEN[reply.status];
  } catch (error) {
    const again = el("button", { type: "button" }, "Try again");
    again.addEventListener("click", () => {
      $("question").value = body.question;
      $("hint").value = body.hint;
      $("database").value = body.database;
      showDatabase();
      ask();
    });
    $("answer").replaceChildren(asked(), el("p", { className: "verdict failed" }, el("strong", {}, "Something went wrong"), ` ${error.message}`), again);
    $("status").textContent = `Something went wrong. ${error.message}`;
  } finally {
    clearInterval(timer);
    send.disabled = false;
  }
}

function useExample(example) {
  $("question").value = example.question;
  $("hint").value = example.hint ?? "";
  $("hint-box").open = Boolean(example.hint);
  ask();
}

async function showDatabase() {
  const database = databases.find(({ id }) => id === $("database").value);
  $("about").textContent = database.description;
  $("examples").replaceChildren(...database.examples.map((example) => {
    const button = el("button", { type: "button", className: "example" }, example.question);
    button.addEventListener("click", () => useExample(example));
    return el("li", {}, button);
  }));
  $("schema").replaceChildren(el("p", { className: "quiet" }, "Loading"));
  let content;
  try {
    const tables = await getJson(`api/databases/${encodeURIComponent(database.id)}/schema`);
    content = tables.map((one) => el("details", { className: "one-table" },
      el("summary", {}, one.name, el("span", { className: "quiet" }, String(one.columns.length))),
      el("ul", {}, ...one.columns.map((column) => {
        const link = one.links.find(({ column: name }) => name === column.name);
        const type = [column.type.toLowerCase(), column.primary_key ? "key" : "", link ? `links to ${link.table}` : ""].filter(Boolean).join(", ");
        return el("li", {}, el("code", {}, column.name), el("span", { className: "quiet" }, ` ${type}`),
          column.description ? el("p", { className: "quiet" }, column.description) : null);
      }))));
  } catch (error) {
    content = [el("p", {}, error.message)];
  }
  if ($("database").value === database.id) $("schema").replaceChildren(...content);
}

$("form").addEventListener("submit", (event) => {
  event.preventDefault();
  ask();
});
$("question").addEventListener("keydown", (event) => {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    ask();
  }
});
$("database").addEventListener("change", () => {
  $("question").value = $("hint").value = "";
  $("hint-box").open = false;
  showDatabase();
});
$("browse").open = matchMedia("(min-width: 860px)").matches;

try {
  databases = await getJson("api/databases");
  $("database").replaceChildren(...databases.map(({ id, title }) => el("option", { value: id }, title)));
  showDatabase();
} catch (error) {
  $("send").disabled = true;
  $("answer").replaceChildren(el("p", { className: "verdict failed" }, el("strong", {}, "The page could not load"), ` ${error.message}`));
}
