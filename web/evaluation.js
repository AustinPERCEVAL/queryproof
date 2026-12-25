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
  const first = validation.systems[0].official.accuracy;
  const last = validation.systems.at(-1).official.accuracy;
  report.replaceChildren(
    el("h1", {}, `Right ${percent(chosen.accuracy)} of the time when it answers`),
    el("p", { className: "lead" }, `It answers ${percent(chosen.coverage)} of questions and declines the rest. If it had to answer everything, ${percent(last)} would be right. The same model before training got ${percent(first)}.`),
    el("p", { className: "quiet" }, `Measured on ${validation.questions} validation questions about 15 databases the model never saw in training. Every question came with a hint, so expect less without one. The settings were chosen with these questions, so the final test may score lower.`),

    el("h2", {}, "Asking for more agreement means fewer but better answers"),
    el("div", { className: "legend" }, el("span", { className: "key series-1" }, "Right, among answered"), el("span", { className: "key series-2" }, "Questions answered")),
    lineChart(labels, [
      { name: "right, among answered", values: levels.map((level) => level.accuracy) },
      { name: "questions answered", values: levels.map((level) => level.coverage) },
    ], { name: `Share answered and share right for each number of agreeing queries. The table below has the same numbers.`, format: (value) => percent(value), mark: { index: data.votes_needed - 1, text: "in use" } }),
    el("p", { className: "quiet axis-name" }, `Queries out of ${votes} that must agree`),
    el("details", {}, el("summary", {}, "Show the numbers"),
      grid(["Must agree", "Answered", "Right, among answered"], levels.map((level) => [`${level.votes} of ${votes}`, percent(level.coverage, 1), percent(level.accuracy, 1)]), "Agreement numbers")),

    el("h2", {}, "What each step added"),
    el("p", {}, "Share of all questions answered correctly, with 95% intervals. The standard score ignores row order and repeated rows. The strict score does not."),
    grid(["System", "Standard score", "Strict score"], validation.systems.map((one) => [one.name, score(one.official), score(one.strict)]), "Scores by system"),
    el("p", { className: "quiet" }, "The last two steps are small enough to be chance. A short reinforcement learning pilot gave no clear gain, and it is not in this model."),

    el("h2", {}, "Test sets"),
    el("p", {}, "These two are kept for the end. Only the base model has been run on them, and the trained model has not been measured yet."),
    grid(["Test set", "Questions", "Standard score", "Strict score"], tests.map((one) => [one.name, one.questions.toLocaleString("en"), score(one.official), score(one.strict)]), "Test set scores"),

    el("h2", {}, "Fitting a 4 GB laptop GPU"),
    el("p", {}, `Q5 is in use. Half of all answers take under ${roundUp(validation.seconds.p50)} seconds, and 95% take under ${roundUp(validation.seconds.p95)}. Measured on an RTX 3050 Ti Laptop GPU, one question at a time.`),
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
