import { assistantState, assistantWord } from './assistant.js';

const tags = { en:'en-US', ru:'ru-RU', zh:'zh-CN', es:'es-ES', kk:'kk-KZ' };
let current;

// Callbacks from a cancelled utterance may arrive after the next one has begun.
export function silence() {
  const previous = current;
  current = null;
  if (!previous) return;
  clearTimeout(previous.watch);
  clearTimeout(previous.syllable);
  window.speechSynthesis?.cancel();
  previous.done('cancelled');
}

export function speak(text, lang, { start, done, boundary } = {}) {
  silence();
  const synth = window.speechSynthesis;
  if (!synth || !window.SpeechSynthesisUtterance) { done?.('unavailable'); return; }
  const voices = synth.getVoices();
  const candidates = voices.filter(v => v.lang.toLowerCase().split(/[-_]/)[0] === lang);
  if (voices.length && !candidates.length) { done?.('unavailable'); return; }
  const u = new SpeechSynthesisUtterance(text);
  u.lang = tags[lang] || tags.en;
  u.rate = .97;
  const voice = candidates.find(v => v.localService && v.lang === u.lang) ||
    candidates.find(v => v.localService) || candidates[0];
  if (voice) u.voice = voice;
  const token = {done: done || (() => {})};
  current = token;
  const finish = reason => {
    if (current !== token) return;
    current = null;
    clearTimeout(token.watch);
    clearTimeout(token.syllable);
    if (reason === 'unavailable') synth.cancel();
    token.done(reason);
  };
  const words = Array.from(text.matchAll(/[\p{Script=Han}]|[^\p{Script=Han}\s]+/gu));
  const word = chunk => {
    const delay = Math.min(650, 110 + chunk.length * 41);
    assistantWord(chunk, delay);
    return delay + (/[.!?。？！,，]$/.test(chunk) ? 170 : 30);
  };
  // Some system voices emit no word boundaries. Pace articulation from text
  // only while the OS reports active playback, replacing it on first boundary.
  const estimate = index => {
    if (current !== token || !words[index] || token.boundaries) return;
    token.syllable = setTimeout(() => estimate(index + 1), word(words[index][0]));
  };
  u.onstart = () => {
    if (current !== token) return;
    clearTimeout(token.watch);
    token.watch = setTimeout(() => finish('unavailable'), Math.max(15000,text.length*400));
    start?.();
    assistantState('speak', text);
    estimate(0);
  };
  u.onboundary = event => {
    if (current !== token || event.name === 'sentence') return;
    token.boundaries = true;
    const rest = text.slice(event.charIndex);
    word(rest.slice(0, event.charLength || rest.match(/^\S+/u)?.[0].length || 1));
    boundary?.(event.charIndex);
  };
  u.onend = () => finish('ended');
  u.onerror = () => finish('unavailable');
  token.watch = setTimeout(() => finish('unavailable'), 5000);
  try { synth.speak(u); } catch { finish('unavailable'); }
}

export const formats = {
  pitch: ['pitch_60','team_pitch'],
  negotiation: ['procurement_discount','incumbent_switch','salary_partnership','scope_timeline','next_step_close'],
  presentation: ['budget_defense','tech_skeptic_demo'],
  qa: ['hostile_qa','unclear_question'],
  discovery: ['discovery_renewal']
};

export function localQuestion(person, line, asked, close) {
  const concrete = /\d|for example|например|por ejemplo|мысалы|比如|例如/iu.test(line);
  const risk = /guarantee|always|гарант|точно|garantiz|кепіл|保证/iu.test(line);
  const clarifying = /[?？]/u.test(line);
  const topics = line.toLowerCase().match(/[\p{L}]{4,}|[\p{Script=Han}]{2}/gu) || [];
  const relevance = question => topics.reduce((score, word) =>
    score + Number(question.toLowerCase().includes(word.slice(0, 5))), 0);
  const ranked = [...person.questions].sort((a,b) => relevance(b) - relevance(a));
  const next = risk ? person.objection : clarifying ? person.probe :
    concrete ? ranked[0] : person.pushback;
  return [next, ...ranked, person.probe, person.objection, person.pushback, close]
    .find(q => q && !asked.includes(q));
}
