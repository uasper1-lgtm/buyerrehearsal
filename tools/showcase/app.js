import { studio, stopStudio } from "./studio.js";
const $ = (selector) => document.querySelector(selector);
const app = $("#app");
const picker = $("#language");
const languages = [...picker.options].map((o) => ({
  id: o.value,
  name: o.text,
}));
const preferred =
  new URLSearchParams(location.search).get("lang") ||
  navigator.language.split("-")[0];
picker.value = languages.some((x) => x.id === preferred) ? preferred : "en";
let state,
  locale,
  engine,
  sequence = 0;
export const uid = () => crypto.randomUUID();
export const esc = (value) =>
  String(value ?? "").replace(
    /[&<>"']/g,
    (c) =>
      ({ "<": "&lt;", ">": "&gt;", "&": "&amp;", "'": "&#39;", '"': "&quot;" })[
        c
      ],
  );
export const i = (name, size = 21) =>
  `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${window.icons[name] || ""}</svg>`;
export const tr = (key) => locale[key] ?? engine[key] ?? key;
export function toast(message) {
  $("#toast").textContent = message;
  $("#toast").className = "on";
  setTimeout(() => ($("#toast").className = ""), 5000);
}
export async function api() {
  throw Error(tr("talk.demo"));
}
const button = (target, label, style = "primary") =>
  `<button class="${style}" data-go="${target}">${tr(label)}</button>`;
const retry = (scenario) =>
  button(scenario, "talk.again") +
  button("practice", "practice.catalog", "secondary");
const stamp = (ms) =>
  ms == null
    ? ""
    : [Math.floor(ms / 60000), Math.floor(ms / 1000) % 60]
        .map((n) => String(n).padStart(2, "0"))
        .join(":") + " ";
function report(r) {
  const item = state.speakers[r.scenario];
  const replies = r.segments.filter((s) => s.role === "learner");
  const text = replies.map((s) => s.text).join(" ");
  const c = r.counts;
  const countQuestions = (text.match(/[?？]/gu) || []).length;
  const example = replies.find((s) =>
    /\d|for example|например|por ejemplo|мысалы|比如|例如/iu.test(s.text),
  );
  const filler = replies.find((s) =>
    /(?:^|[^\p{L}])(?:um+|uh+|эм+|типа|pues|яғни)(?=$|[^\p{L}])|那个|嗯/iu.test(
      s.text,
    ),
  );
  const zh = picker.value === "zh";
  const words = (
    text.match(
      zh ? /[\p{Script=Han}]|[\p{Script=Latin}\d]+/gu : /[\p{L}\p{N}]+/gu,
    ) || []
  ).length;
  const measures = [];
  const feedback = [];
  if (text) {
    measures.push(
      [zh ? "talk.characters" : "progress.words", words],
      ["progress.questions", countQuestions],
    );
    if (example) feedback.push(["strength.specific", example]);
    if (filler) feedback.push(["exercise.filler", filler]);
    if (!countQuestions) feedback.push(["exercise.clarify", replies.at(-1)]);
    if (!example) feedback.push(["exercise.example", replies[0]]);
    if (example && countQuestions)
      feedback.push(["exercise.next", replies.at(-1)]);
  }
  if (c.voice) {
    measures.push(["progress.pauses", c.pauses]);
    if (!c.pauses && r.seconds > 20) feedback.push(["exercise.pause"]);
  }
  if (c.frames >= 6) {
    measures.push(
      ["progress.face", Math.round((c.face * 100) / c.frames) + "%"],
      ["progress.hands", Math.round((c.hands * 100) / c.frames) + "%"],
    );
    if (c.face / c.frames < 0.55) feedback.push(["talk.frame"]);
    else if (!c.hands) feedback.push(["talk.gesture"]);
  }
  const role = (s) =>
    s.role === "buyer" ? item.buyer : tr("studio.role_" + s.role);
  const transcript = r.consent.transcript ? r.segments : [];
  app.innerHTML = `<article class="panel box report-card demo-report">
    <span class="eyebrow">${tr("progress.reports")} · ${stamp(r.seconds * 1000)}</span>
    <h1>${esc(item.title)}</h1><p>${esc(r.goal || item.goal)}</p>
    <div class="metrics-grid">${measures.map(([k, n]) => `<div class="stat"><span>${tr(k)}</span><b>${n}</b></div>`).join("")}</div>
    <ul class="advice-list">${feedback.map(([k, s]) => `<li><b>${tr(k)}</b>${s && r.consent.transcript ? `<q>${stamp(s.start_ms)}${esc(s.text)}</q>` : ""}</li>`).join("") || `<li>${tr(text || c.voice || c.frames ? "summary.partial" : "summary.silent")}</li>`}</ul>
    <div class="panel box"><h3>${tr("practice.coach")}</h3><p>${esc(item.model.join(" "))}</p></div>
    <div class="actions">${retry(r.scenario)}</div>
    ${
      transcript.length
        ? `<div class="spread"><h2>${tr("progress.transcript")}</h2><button id="export" class="secondary">${tr("progress.export_txt")}</button></div>
    ${transcript.map((s) => `<p class="segment-live ${s.role}"><b>${stamp(s.start_ms)}${esc(role(s))}</b> ${esc(s.text)}</p>`).join("")}`
        : ""
    }</article>`;
  if ($("#export"))
    $("#export").onclick = () => {
      const link = document.createElement("a");
      link.download = "Mira-" + r.scenario + ".txt";
      link.href = URL.createObjectURL(
        new Blob(
          [
            transcript
              .map((s) => stamp(s.start_ms) + role(s) + " — " + s.text)
              .join("\n\n"),
          ],
          { type: "text/plain;charset=utf-8" },
        ),
      );
      link.click();
      setTimeout(() => URL.revokeObjectURL(link.href), 2000);
    };
  scrollTo(0, 0);
}
function route(id) {
  stopStudio();
  if (id === "practice") {
    app.innerHTML = `<h1>${tr("practice.catalog")}</h1><div class="grid three">${state.scenarios
      .map(
        (s) => `
      <button class="panel demo-pick" data-go="${s.id}"><span class="eyebrow">${esc(s.buyer)}</span><h3>${esc(s.title)}</h3>
      <p>${esc(s.context)}</p><span class="link">${tr("talk.start")} →</span></button>`,
      )
      .join("")}</div>`;
  } else studio(app, state, null, id, report);
  scrollTo(0, 0);
}
async function load() {
  const seq = ++sequence;
  const lang = picker.value;
  const id = $("#scenario")?.value || "pitch_60";
  const [dict, bundle] = await Promise.all(
    ["locales", "scenarios"].map(async (folder) => {
      const response = await fetch("/static/" + folder + "/" + lang + ".json");
      if (!response.ok) throw Error(response.status);
      return response.json();
    }),
  );
  if (seq !== sequence) return;
  document.documentElement.lang = lang;
  engine = bundle.engine;
  locale = {
    ...dict,
    "studio.consent_transcript": dict["talk.show"],
    "studio.transcript_ttl": "",
    "studio.consent_note": dict["footer.privacy"],
    "studio.end_confirm": dict["talk.finish"],
  };
  $("#demo").textContent = $("#mobile-demo").textContent = tr("talk.demo");
  picker.setAttribute("aria-label", languages.find((x) => x.id === lang).name);
  state = {
    demo: true,
    ai: false,
    languages,
    profile: {
      language: lang,
      practice_language: lang,
      motion: "full",
      sound: true,
      focus: "structure",
      goal: "",
    },
    speakers: bundle.scenarios,
    scenarios: Object.entries(bundle.scenarios).map(([id, s]) => ({
      ...s,
      id,
    })),
    closing: engine.closing,
    features: {},
  };
  route(id);
}
function leave() {
  return !$("#end") || $("#end").hidden || confirm(tr("studio.end_confirm"));
}
document.addEventListener("click", (event) => {
  const target = event.target.closest("[data-go]");
  if (target && state && leave()) route(target.dataset.go);
});
window.addEventListener("pagehide", stopStudio);
window.addEventListener("pageshow", (event) => {
  if (event.persisted) load();
});
picker.onchange = () => {
  if (leave()) load();
  else picker.value = state.profile.language;
};
load().catch(() => {
  app.innerHTML = '<button class="primary">↻ BuyerRehearsal</button>';
  app.querySelector("button").onclick = () => location.reload();
});
