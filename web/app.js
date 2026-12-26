import { answerView, verdict, waitingMarks } from "./answer.js";
import { el, getJson, icon, showHealth } from "./shared.js";

const $ = (id) => document.getElementById(id);
const QUERIES = 9;
const SPOKEN = { answered: "Answer ready", declined: "No answer, not sure enough", failed: "No answer, the queries failed" };
let databases = [];

const current = () => databases.find(({ id }) => id === document.querySelector("#databases :checked").value);

function showHint(open) {
  $("hint-box").hidden = !open;
  $("hint-toggle").setAttribute("aria-expanded", String(open));
  $("hint-toggle").textContent = open ? "Remove hint" : "Add hint";
  if (!open) $("hint").value = "";
}

function show(...parts) {
  $("answer").hidden = false;
  $("answer").replaceChildren(...parts);
  $("answer").scrollIntoView({ block: "nearest" });
}

async function ask() {
  const send = $("send");
  if (send.disabled || !$("form").reportValidity()) return;
  const { id: database, title } = current();
  const body = { database, question: $("question").value, hint: $("hint").value };
  const asked = (more = "") => el("div", { className: "asked" }, el("h2", {}, body.question.trim()), el("p", { className: "quiet" }, title + more));
  const clock = el("span", {}, "0 seconds");
  const started = performance.now();
  const timer = setInterval(() => (clock.textContent = `${Math.floor((performance.now() - started) / 1000)} seconds`), 1000);
  send.disabled = true;
  $("status").textContent = "Working on it";
  show(asked(), verdict("waiting", `Writing ${QUERIES} queries`, ["Then each one runs and the results are compared. ", clock, " so far."], waitingMarks(QUERIES)));
  try {
    const reply = await getJson("api/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(300_000),
    });
    show(asked(`, ${reply.status === "answered" ? "answered" : "checked"} in ${reply.total_seconds.toFixed(1)} seconds`), ...answerView(reply));
    $("status").textContent = SPOKEN[reply.status];
  } catch (error) {
    const again = el("button", { type: "button", className: "retry" }, "Try again");
    again.addEventListener("click", () => {
      document.querySelector(`#databases [value="${CSS.escape(body.database)}"]`).checked = true;
      showDatabase();
      $("question").value = body.question;
      showHint(Boolean(body.hint));
      $("hint").value = body.hint;
      ask();
    });
    show(asked(), verdict("failed", "Something went wrong", error.message), again);
    $("status").textContent = `Something went wrong. ${error.message}`;
    showHealth();
  } finally {
    clearInterval(timer);
    send.disabled = false;
  }
}

function useExample(example) {
  $("question").value = example.question;
  showHint(Boolean(example.hint));
  $("hint").value = example.hint ?? "";
  ask();
}

async function showDatabase() {
  const database = current();
  $("title").textContent = database.title;
  $("about").textContent = database.description;
  $("examples").replaceChildren(...database.examples.map((example) => {
    const button = el("button", { type: "button", className: "example" }, el("span", {}, example.question), icon("arrow"));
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
  if (current().id === database.id) $("schema").replaceChildren(...content);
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
$("hint-toggle").addEventListener("click", () => {
  showHint($("hint-box").hidden);
  $($("hint-box").hidden ? "question" : "hint").focus();
});
$("databases").addEventListener("change", () => {
  $("question").value = "";
  showHint(false);
  showDatabase();
});
$("browse").open = matchMedia("(min-width: 1180px)").matches;

showHealth();
try {
  databases = await getJson("api/databases");
  $("databases").replaceChildren(...databases.map(({ id, title }, i) =>
    el("label", { className: "row" }, el("input", { type: "radio", name: "database", value: id, checked: i === 0 }), icon("database"), title)));
  showDatabase();
} catch (error) {
  $("send").disabled = true;
  show(el("div", { className: "asked" }), verdict("failed", "The page could not load", error.message));
}
