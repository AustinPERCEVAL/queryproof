import { el, getJson, lineChart, percent } from "./shared.js";

const report = document.getElementById("report");

function grid(columns, rows, name) {
  return el("div", { className: "table", tabIndex: 0, role: "region", "aria-label": name },
    el("table", {},
      el("thead", {}, el("tr", {}, ...columns.map((column, i) => el("th", { scope: "col", className: i ? "number" : "" }, column)))),
      el("tbody", {}, ...rows.map((row) => el("tr", {}, ...row.map((value, i) => el("td", { className: i ? "number" : "" }, value)))))));
}

const score = ({ accuracy, interval }) => `${percent(accuracy, 1)} (${percent(interval[0], 0)} to ${percent(interval[1], 0)})`;

const roundUp = (seconds) => (Math.ceil(seconds * 10) / 10).toFixed(1); // So "under" stays true.

function show(data) {
  const { validation, tests, versions, votes } = data;
  const levels = validation.thresholds.slice(1);
  const chosen = validation.thresholds[data.votes_needed];
  const labels = levels.map(({ votes: needed }) => String(needed));
  const [standard, hard] = tests;
  report.replaceChildren(
    el("h1", {}, `Right ${percent(standard.declining.accuracy)} of the time when it answers`),
    el("p", { className: "lead" }, `On the standard BIRD test it answers ${percent(standard.declining.coverage)} of questions and declines the rest. If it had to answer everything, ${percent(standard.app.official.accuracy)} would be right. The same model before training got ${percent(standard.base.official.accuracy)}.`),
    el("p", { className: "lead" }, `It fails on the much harder ${hard.name}: ${percent(hard.app.official.accuracy)} right, about the same as before training. It declines ${percent(1 - hard.declining.coverage)} of those questions, and most of the few it answers are wrong.`),

    el("h2", {}, "Final test"),
    el("p", {}, "Run once, after all code and settings were frozen. The model never saw these databases in training. The standard score ignores row order and repeated rows. The strict score does not. Brackets show 95% intervals."),
    grid(["Test set", "Questions", "Before training", "The app", "The app, strict score", "Answered", "Right, among answered"], tests.map((one) => [one.name, one.questions.toLocaleString("en"), score(one.base.official), score(one.app.official), score(one.app.strict), percent(one.declining.coverage, 1), score(one.declining)]), "Final test scores"),

    el("h2", {}, "Asking for more agreement means fewer but better answers"),
    el("p", {}, `Measured on ${validation.questions} validation questions, which were also used to choose the settings. ${data.votes_needed} of ${votes} is in use. There it answered ${percent(chosen.coverage)} and was right on ${percent(chosen.accuracy)} of those.`),
    el("div", { className: "legend" }, el("span", { className: "key series-1" }, "Right, among answered"), el("span", { className: "key series-2" }, "Questions answered")),
    lineChart(labels, [
      { name: "right, among answered", values: levels.map((level) => level.accuracy) },
      { name: "questions answered", values: levels.map((level) => level.coverage) },
    ], { name: `Share answered and share right for each number of agreeing queries. The table below has the same numbers.`, format: (value) => percent(value), mark: { index: data.votes_needed - 1, text: "in use" } }),
    el("p", { className: "quiet axis-name" }, `Queries out of ${votes} that must agree`),
    el("details", {}, el("summary", {}, "Show the numbers"),
      grid(["Must agree", "Answered", "Right, among answered"], levels.map((level) => [`${level.votes} of ${votes}`, percent(level.coverage, 1), percent(level.accuracy, 1)]), "Agreement numbers")),

    el("h2", {}, "What each step added"),
    el("p", {}, "Share of all validation questions answered correctly, with 95% intervals."),
    grid(["System", "Standard score", "Strict score"], validation.systems.map((one) => [one.name, score(one.official), score(one.strict)]), "Scores by system"),
    el("p", { className: "quiet" }, "The last two steps are small enough to be chance. A short reinforcement learning pilot gave no clear gain, and it is not in this model."),

    el("h2", {}, "Fitting a 4 GB laptop GPU"),
    el("p", {}, `Q5 is in use. On the ${standard.name} test, half of all answers took under ${roundUp(standard.seconds.p50)} seconds, and 95% took under ${roundUp(standard.seconds.p95)}. That is one question at a time on an RTX 3050 Ti Laptop GPU in the laptop's quiet mode. The table is from validation.`),
    grid(["Version", "File", "GPU memory", "Speed", "Right, one query"], versions.map((one) => [
      one.name.split("_")[0], `${(one.file_mb / 1000).toFixed(1)} GB`, `${(one.gpu_mib_peak / 1024).toFixed(1)} GiB`, `${Math.round(one.tokens_per_second)} tokens/s`, percent(one.accuracy, 1),
    ]), "Model versions"),
  );
}

try {
  show(await getJson("api/results"));
} catch (error) {
  document.getElementById("message").textContent = `The results could not load. ${error.message}`;
}
