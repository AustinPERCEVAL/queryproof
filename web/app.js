import { groupsOf, marks, queriesCard, resultTabs, tally, verdict, verdictOf } from "./answer.js";
import { poses, startScene } from "./scene.js";
import { el, getJson, icon, lineChart, percent, showHealth } from "./shared.js";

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

// The outcome strip: the strands behind it show how the queries agree.
function outcome(body, title, note) {
  const canvas = el("canvas", { "aria-hidden": "true" });
  const card = el("section", { className: "card outcome" }, canvas,
    el("header", { className: "asked" }, el("h2", {}, body.question.trim()), el("p", { className: "quiet" }, title)));
  $("answer").hidden = false;
  $("answer").replaceChildren(card);
  const pose = startScene(canvas, poses.one(), { reach: 0.34 });
  pose(poses.apart());
  return (changed, line, ...parts) => {
    if (changed) pose(changed);
    card.querySelector(".quiet").textContent = line;
    card.replaceChildren(canvas, card.querySelector(".asked"), ...parts);
  };
}

async function ask() {
  const send = $("send");
  if (send.disabled || !$("form").reportValidity()) return;
  const { id: database, title } = current();
  const body = { database, question: $("question").value, hint: $("hint").value };
  const update = outcome(body, title);
  const clock = el("p", { className: "figure" }, "0", el("small", {}, " s"));
  const started = performance.now();
  const timer = setInterval(() => (clock.firstChild.textContent = String(Math.floor((performance.now() - started) / 1000))), 1000);
  send.disabled = true;
  $("status").textContent = "Working on it";
  update(null, title, el("div", { className: "tally" }, clock), verdict("waiting", `Writing ${QUERIES} queries`, "Then each one runs, and the results are compared."));
  $("answer").scrollIntoView({ block: "start", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  try {
    const reply = await getJson("api/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
      signal: AbortSignal.timeout(300_000),
    });
    const groups = groupsOf(reply);
    update(poses.votes(groups), `${title}, ${reply.total_seconds.toFixed(1)} seconds`, tally(reply), verdictOf(reply), marks(groups));
    $("answer").append(el("section", { className: "card result", "aria-label": "Result" }, ...resultTabs(reply)), queriesCard(reply));
    $("status").textContent = SPOKEN[reply.status];
  } catch (error) {
    const again = el("button", { type: "button" }, "Try again");
    again.addEventListener("click", () => {
      document.querySelector(`#databases [value="${CSS.escape(body.database)}"]`).checked = true;
      showDatabase();
      $("question").value = body.question;
      showHint(Boolean(body.hint));
      $("hint").value = body.hint;
      ask();
    });
    update(poses.votes(Array(QUERIES).fill(null)), title, el("div", {}), verdict("failed", "Something went wrong", error.message), again);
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
  $("question").placeholder = `Ask about ${database.title.toLowerCase()}`;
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
    content = tables.map((one) => el("details", {},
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

const top = (title, name) => el("header", { className: "card-top" }, el("h3", {}, title), icon(name));

function overview({ votes, votes_needed: needed, validation, tests: [standard, hard], versions }) {
  const levels = validation.thresholds.slice(1);
  const bar = (name, share) => {
    const fill = el("span", { className: "bar-fill" });
    fill.style.width = percent(share, 1);
    return el("div", {}, name, el("b", {}, percent(share, 1)), el("span", { className: "track", "aria-hidden": "true" }, fill));
  };
  $("card-accuracy").replaceChildren(top("Right when it answers", "check"),
    el("div", {}, el("p", { className: "figure" }, percent(standard.declining.accuracy, 1)),
      el("p", { className: "quiet" }, `On the standard BIRD test, where it answers ${percent(standard.declining.coverage)} of ${standard.questions.toLocaleString("en")} questions and declines the rest`)),
    el("div", {}, lineChart(levels.map((level) => String(level.votes)), [{ name: "right, among answered", values: levels.map((level) => level.accuracy) }, { name: "questions answered", values: levels.map((level) => level.coverage) }],
      { name: "More agreement gives fewer but better answers. The Accuracy page has the numbers.", format: (value) => percent(value), mark: { index: needed - 1, text: "in use" }, height: 236 }),
      el("p", { className: "legend quiet" }, el("span", { className: "key series-1" }, "Right"), el("span", { className: "key series-2" }, "Answered"), el("span", {}, `by votes needed out of ${votes}, on validation data`))));
  $("card-training").replaceChildren(top("If it answered everything", "chart"),
    el("div", { className: "pair" }, bar("Before training", standard.base.official.accuracy), bar("The app", standard.app.official.accuracy)));
  const used = versions.find(({ name }) => name === "Q5_K_M");
  $("card-local").replaceChildren(top("Runs on a laptop", "chip"),
    el("p", { className: "figure" }, (used.gpu_mib_peak / 1024).toFixed(1), el("small", {}, " GiB")),
    el("p", { className: "quiet" }, `of GPU memory, and half of all answers in ${standard.seconds.p50.toFixed(1)} seconds or less`));
  $("card-hard").replaceChildren(top("Where it fails", "alert"),
    el("p", { className: "figure" }, percent(hard.app.official.accuracy, 1)),
    el("p", { className: "quiet" }, `right on ${hard.name}, a much harder test. It declines ${percent(1 - hard.declining.coverage)} of it`));
}

startScene($("scene"), poses.idle(), { anchor: $("form"), reach: 0.36 });
startScene($("scene-small"), poses.votes([0, 0, 0, 0, 0, 0, 0, 1, null]), { reach: 0.5 });

showHealth();
try {
  databases = await getJson("api/databases");
  $("databases").append(...databases.map(({ id, title }, i) =>
    el("label", { className: "chip" }, el("input", { type: "radio", name: "database", value: id, checked: i === 0 }), title)));
  showDatabase();
} catch (error) {
  $("send").disabled = true;
  $("databases").append(el("p", { className: "note" }, `The page could not load. ${error.message}`));
}
try {
  overview(await getJson("api/results"));
} catch (error) {
  $("card-accuracy").replaceChildren(el("p", {}, `The results could not load. ${error.message}`));
}
