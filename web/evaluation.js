import { poses, startScene } from "./scene.js";
import { el, getJson, lineChart, percent, showHealth } from "./shared.js";

const report = document.getElementById("report");

function grid(columns, rows, name) {
  return el("div", { className: "table", tabIndex: 0, role: "region", "aria-label": name },
    el("table", {},
      el("thead", {}, el("tr", {}, ...columns.map((column, i) => el("th", { scope: "col", className: i ? "number" : "" }, column)))),
      el("tbody", {}, ...rows.map((row) => el("tr", {}, ...row.map((value, i) => el("td", { className: i ? "number" : "" }, value)))))));
}

const score = ({ accuracy, interval }) => `${percent(accuracy, 1)} (${percent(interval[0], 0)} to ${percent(interval[1], 0)})`;

const roundUp = (seconds) => (Math.ceil(seconds * 10) / 10).toFixed(1); // So "under" stays true.

const part = (title, text, ...content) => el("section", { className: "part" }, el("header", {}, el("h2", {}, title), text ? el("p", { className: "quiet" }, text) : null), ...content);

function figures(one, className = "") {
  const items = [
    ["Right when it answers", percent(one.declining.accuracy, 1), `95% interval ${percent(one.declining.interval[0], 0)} to ${percent(one.declining.interval[1], 0)}`],
    ["Questions it answers", percent(one.declining.coverage, 1), "It declines the rest"],
    ["Right if it always answered", percent(one.app.official.accuracy, 1), "With no declining"],
    ["Before training", percent(one.base.official.accuracy, 1), "Same model, one query"],
  ];
  const list = el("dl", { className: `figures ${className}` }, ...items.map(([name, value, note]) => el("div", { className: "card" }, el("dt", {}, name), el("dd", { className: "figure" }, value), el("dd", {}, note))));
  if (className) {
    const canvas = el("canvas", { "aria-hidden": "true" });
    list.firstChild.prepend(canvas);
    startScene(canvas, poses.votes([0, 0, 0, 0, 0, 0, 0, 0, 1]), { reach: 0.4 });
  }
  return list;
}

function show(data) {
  const { validation, tests, versions, votes } = data;
  const levels = validation.thresholds.slice(1);
  const chosen = validation.thresholds[data.votes_needed];
  const labels = levels.map(({ votes: needed }) => String(needed));
  const [standard, hard] = tests;
  report.replaceChildren(
    el("header", { className: "page-title" },
      el("h1", {}, `Right ${percent(standard.declining.accuracy)} of the time when it answers`),
      el("p", {}, "Two public tests on databases the model never saw in training. Each was run once, after all code and settings were frozen.")),

    part("Standard BIRD test", `${standard.questions.toLocaleString("en")} questions, each with a short hint about the data.`, figures(standard, "main")),

    part(`${hard.name}, a much harder test`, `${hard.questions} long questions that need complex SQL. The app fails here, and training made no real difference. It declines ${percent(1 - hard.declining.coverage)} of them, and most of the few answers it gives are wrong.`, figures(hard)),

    part("Asking for more agreement means fewer but better answers", `Measured on ${validation.questions} validation questions, which were also used to choose the settings. ${data.votes_needed} of ${votes} is in use. There it answered ${percent(chosen.coverage)} and was right on ${percent(chosen.accuracy)} of those.`,
      el("div", { className: "card pad" },
        el("div", { className: "legend" }, el("span", { className: "key series-1" }, "Right, among answered"), el("span", { className: "key series-2" }, "Questions answered")),
        lineChart(labels, [
          { name: "right, among answered", values: levels.map((level) => level.accuracy) },
          { name: "questions answered", values: levels.map((level) => level.coverage) },
        ], { name: "Share answered and share right for each number of agreeing queries. The table below has the same numbers.", format: (value) => percent(value), mark: { index: data.votes_needed - 1, text: "in use" } }),
        el("p", { className: "quiet axis-name" }, `Queries out of ${votes} that must agree`),
        el("details", {}, el("summary", {}, "Show the numbers"),
          grid(["Must agree", "Answered", "Right, among answered"], levels.map((level) => [`${level.votes} of ${votes}`, percent(level.coverage, 1), percent(level.accuracy, 1)]), "Agreement numbers")))),

    part("What each step added", "Share of all validation questions answered correctly, with 95% intervals.",
      grid(["System", "Standard score", "Strict score"], validation.systems.map((one) => [one.name, score(one.official), score(one.strict)]), "Scores by system"),
      el("p", { className: "quiet" }, "The last two steps are small enough to be chance. A short reinforcement learning pilot gave no clear gain, and it is not in this model.")),

    part("Fitting a 4 GB laptop GPU", `Q5 is in use. On the standard test, half of all answers took under ${roundUp(standard.seconds.p50)} seconds, and 95% took under ${roundUp(standard.seconds.p95)}. That is one question at a time on an RTX 3050 Ti Laptop GPU in the laptop's quiet mode. The table is from validation.`,
      grid(["Version", "File", "GPU memory", "Speed", "Right, one query"], versions.map((one) => [
        one.name.split("_")[0], `${(one.file_mb / 1000).toFixed(1)} GB`, `${(one.gpu_mib_peak / 1024).toFixed(1)} GiB`, `${Math.round(one.tokens_per_second)} tokens/s`, percent(one.accuracy, 1),
      ]), "Model versions")),

    part("All test scores", "The standard score ignores row order and repeated rows. The strict score does not. Brackets show 95% intervals.",
      grid(["Test", "Before, standard", "App, standard", "Before, strict", "App, strict"], tests.map((one) => [one.name, score(one.base.official), score(one.app.official), score(one.base.strict), score(one.app.strict)]), "All test scores")),
  );
}

showHealth();
try {
  show(await getJson("api/results"));
} catch (error) {
  document.getElementById("message").textContent = `The results could not load. ${error.message}`;
}
