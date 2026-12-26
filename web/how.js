import { attemptsList, groupsOf, marks, resultTabs, verdictOf } from "./answer.js";
import { poses, startScene } from "./scene.js";
import { el, getJson, icon, showHealth } from "./shared.js";

const $ = (id) => document.getElementById(id);
const text = (...parts) => el("p", {}, ...parts);
const block = (content, name) => el("pre", { tabIndex: 0, "aria-label": name }, content);

// Every step gets the recorded example and returns what to show. The strands follow along.
const STEPS = [
  ["Question", ({ database, question, hint }) => [
    text("A person asks in plain English. A hint can explain what a word means in this data."),
    block(`Database: ${database}\nQuestion: ${question}${hint ? `\nHint: ${hint}` : ""}`, "Question"),
  ]],
  ["Search the database", ({ values }) => [
    text("Before the model sees anything, the app looks for words of the question among the stored values, and picks the tables and columns that matter."),
    ...(values.length
      ? values.map((one) => el("p", { className: "found" }, icon("database"), el("strong", {}, one.values.join(", ")), el("span", { className: "quiet" }, `is stored in ${one.table}, column ${one.column}`)))
      : [el("p", { className: "note" }, "No word of this question is a stored value. The model has to work from the table and column names alone.")]),
  ]],
  ["Build the prompt", ({ prompt }) => [
    text("The model gets the relevant tables written as SQL, with notes and example values, then the question. The format is exactly the one used in training."),
    block(prompt, "Prompt"),
  ]],
  ["Write nine queries", ({ reply }) => [
    text("The model answers once without randomness and eight times with some. Queries that came out the same are shown together."),
    attemptsList(reply, false),
  ]],
  ["Run and compare", ({ reply }) => [
    text("Each query runs in the read-only sandbox. Queries with the same result get the same letter, and a cross means the query did not run."),
    marks(groupsOf(reply)),
    text(`The largest group has ${reply.votes} of ${reply.planned}. ${reply.votes_needed} are needed.`),
  ]],
  ["Answer or decline", ({ reply }) => [
    text(reply.status === "answered"
      ? "Enough queries agree, so the person gets the answer, with the SQL to check it."
      : "Too few agree, so the app does not answer. That is the right call here: the most common result says 6 for every state, because those queries counted rows of a statistics table and not institutions. California alone has 350 in this data."),
    verdictOf(reply),
    el("div", {}, ...resultTabs(reply)),
  ]],
];

const poseFor = (groups) => [poses.one(), poses.one(), poses.one(), poses.apart(), poses.votes(groups), poses.votes(groups)][step];

let examples = [];
let example = 0;
let step = 0;

function show() {
  $("choose").querySelectorAll("button").forEach((button, i) => button.setAttribute("aria-pressed", String(i === example)));
  $("step-list").querySelectorAll("button").forEach((button, i) => {
    button.setAttribute("aria-selected", String(i === step));
    button.tabIndex = i === step ? 0 : -1;
  });
  const [name, content] = STEPS[step];
  move(poseFor(groupsOf(examples[example].reply)));
  const next = el("button", { type: "button" }, step < STEPS.length - 1 ? "Next step" : "Start again", icon("arrow"));
  next.addEventListener("click", () => {
    step = (step + 1) % STEPS.length;
    show();
    $("step").focus({ preventScroll: true });
  });
  $("step").setAttribute("aria-label", name);
  $("step").replaceChildren(el("h3", {}, name), ...content(examples[example]), el("div", { className: "step-end" }, next));
}

const move = startScene($("scene"), poses.one(), { reach: 0.44 });
$("step-list").append(...STEPS.map(([name], i) => {
  const button = el("button", { type: "button", role: "tab", "aria-controls": "step" }, el("span", { className: "step-number", "aria-hidden": "true" }, String(i + 1)), name);
  button.addEventListener("click", () => {
    step = i;
    show();
  });
  return button;
}));
$("step-list").addEventListener("keydown", (event) => {
  const by = { ArrowDown: 1, ArrowRight: 1, ArrowUp: -1, ArrowLeft: -1 }[event.key];
  if (!by) return;
  event.preventDefault();
  step = (step + by + STEPS.length) % STEPS.length;
  show();
  $("step-list").children[step].focus();
});

showHealth();
try {
  examples = await getJson("examples.json");
  $("choose").replaceChildren(...examples.map(({ question, reply }, i) => {
    const button = el("button", { type: "button", className: "plain" }, icon(reply.status === "answered" ? "check" : "alert"), `${reply.status === "answered" ? "Answered" : "Declined"}: ${question.length > 60 ? `${question.slice(0, 56).trimEnd()}…` : question}`);
    button.addEventListener("click", () => {
      example = i;
      show();
    });
    return button;
  }));
  show();
} catch (error) {
  $("message").textContent = `The example could not load. ${error.message}`;
}
