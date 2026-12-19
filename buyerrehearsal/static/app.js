import { speak, silence } from './speaker.js';
import { studio, stopStudio } from './studio.js';
import { mountAssistant, assistantState, stopAssistant } from './assistant.js';

const $ = (selector, root = document) => root.querySelector(selector);
const app = $('#app');
const dialog = $('#dialog');
const localeMap = { en: 'en-US', ru: 'ru-RU', zh: 'zh-CN', es: 'es-ES', kk: 'kk-KZ' };
let state = null;
let locale = {};
let initial = {};
let lang = 'en';
let page = 'home';
let arg = '';
let calendar = null;
let lessonData = null;
let timerHandle = null;
let toastTimer = null;
let moveFrom = null;
let assistantReady = false;

export const esc = (value) => String(value ?? '').replace(/[&<>"']/g, (char) => ({
  '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'
}[char]));

export const i = (name, size = 21) => `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.9" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${window.icons?.[name] || ''}</svg>`;
export const uid = () => crypto.randomUUID();
export const tr = (key, params = {}) => {
  let text = locale[key] ?? key;
  for (const [name, value] of Object.entries(params)) text = text.replaceAll(`{${name}}`, value);
  return text;
};
export const fmt = (date, options = {}) => new Intl.DateTimeFormat(localeMap[lang] || 'en-US', options).format(new Date(date));
const number = (value) => new Intl.NumberFormat(localeMap[lang] || 'en-US').format(value);
const stamp = (date) => [date.getFullYear(), String(date.getMonth() + 1).padStart(2, '0'), String(date.getDate()).padStart(2, '0')].join('-');
const today = () => stamp(new Date());
const go = (key, text, cls = 'primary', extra = '') => `<button class="${cls}" data-go="${key}" ${extra}>${text}</button>`;

export function toast(text) {
  const node = $('#toast');
  node.textContent = text;
  node.className = 'on';
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => { node.className = ''; }, 4600);
}

export async function api(op, data = {}) {
  const csrf = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/)?.[1];
  const response = await fetch('/api/' + op, {
    method: 'POST',
    headers: { 'X-CSRFToken': csrf || '', 'Content-Type': 'application/json', 'X-Lang': lang },
    body: JSON.stringify(data)
  });
  if (response.status === 403) throw Error(tr('errors.csrf'));
  if (!response.headers.get('content-type')?.includes('application/json')) throw Error(tr('errors.server'));
  const result = await response.json();
  if (!response.ok) throw Error(result.error || tr('common.error'));
  return result;
}

async function loadLocale(code) {
  const target = ['en', 'ru', 'zh', 'es', 'kk'].includes(code) ? code : 'en';
  const response = await fetch(`/static/locales/${target}.json`, { cache: 'no-cache' });
  locale = await response.json();
  lang = target;
  document.documentElement.lang = target;
}

function setAssistant(mode, text) {
  if (assistantReady) assistantState(mode, text);
}

function streak() {
  const days = state.progress.days || [];
  const cursor = new Date();
  if (!days.includes(stamp(cursor))) cursor.setDate(cursor.getDate() - 1);
  let count = 0;
  while (days.includes(stamp(cursor))) {
    count += 1;
    cursor.setDate(cursor.getDate() - 1);
  }
  return count;
}

function record(index) {
  return state.progress.lessons?.[index] || {};
}

function passed(index) {
  return Number(record(index).score || 0) >= 80;
}

function completedLessons() {
  return state.lessons.filter((item) => passed(item.index)).length;
}

function meter(value, max) {
  const width = Math.max(0, Math.min(100, max ? value / max * 100 : 0));
  return `<div class="meter" role="progressbar" aria-valuenow="${value}" aria-valuemin="0" aria-valuemax="${max}"><div style="width:${width}%"></div></div>`;
}

function weekPanel() {
  const days = state.progress.days || [];
  const labels = lang === 'ru' ? ['Пн', 'Вт', 'Ср', 'Чт', 'Пт', 'Сб', 'Вс']
    : lang === 'zh' ? ['一', '二', '三', '四', '五', '六', '日']
    : lang === 'es' ? ['L', 'M', 'X', 'J', 'V', 'S', 'D']
    : lang === 'kk' ? ['Дс', 'Сс', 'Ср', 'Бс', 'Жм', 'Сб', 'Жс']
    : ['M', 'T', 'W', 'T', 'F', 'S', 'S'];
  const doneToday = +days.includes(today());
  return `<div class="panel today-card">
    <div class="spread"><h3>${tr('home.daily_goal')}</h3><span class="miniIcon">${i('Target', 22)}</span></div>
    <div class="spread small"><b>${doneToday ? tr('home.goal_done') : tr('home.goal_pending')}</b><strong>${doneToday} / 1</strong></div>
    ${meter(doneToday, 1)}
    <div class="week" aria-label="${tr('home.week')}">${labels.map((label, n) => {
      const date = new Date();
      date.setDate(date.getDate() - (date.getDay() + 6) % 7 + n);
      const done = days.includes(stamp(date));
      return `<span class="${stamp(new Date()) === stamp(date) ? 'todayMark' : ''}">${label}<b class="${done ? 'complete' : ''}">${done ? i('Check', 16) : date.getDate()}</b></span>`;
    }).join('')}</div>
  </div>`;
}

function header() {
  $('#nav').setAttribute('aria-label', tr('nav.main'));
  const nav = [
    ['home', 'BookOpen', 'nav.home'],
    ['practice', 'Mic', 'nav.practice'],
    ['people', 'Users', 'nav.coaches'],
    ['progress', 'ChartNoAxesColumn', 'nav.progress']
  ];
  const active = page === 'lesson' ? 'home' : page === 'chat' || page === 'studio' || page === 'video' || page === 'write' ? 'practice' : page === 'live' ? 'people' : page;
  $('#nav').innerHTML = nav.map(([key, icon, label]) =>
    `<button data-go="${key}" class="${active === key ? 'active' : ''}" aria-current="${active === key ? 'page' : 'false'}">${i(icon, 20)}<span>${tr(label)}</span></button>`
  ).join('');
  const name = state.profile.display_name || state.profile.name || '';
  $('#account').innerHTML = `<button class="streak" data-go="progress" title="${tr('home.streak')}">${i('Flame', 21)} ${streak()}</button>
    <button class="language-button" data-language aria-label="${tr('common.language')}" title="${tr('common.language')}">${i('Globe', 20)}</button>
    <button class="avatar" data-account aria-label="${tr('account.title')}">${name ? esc(name[0].toUpperCase()) : i('UserRound', 21)}</button>`;
  const titleKey = page === 'practice' ? 'practice.title' : page === 'progress' ? 'progress.title' : page === 'people' ? 'booking.title' : page === 'studio' || page === 'video' ? 'studio.title' : page === 'write' ? 'home.rehearse' : page === 'chat' || page === 'lesson' ? 'practice.title' : 'nav.home';
  document.title = `${tr('app.name')} · ${tr(titleKey)}`;
}

function verifyBanner() {
  if (state.profile.guest || state.profile.email_verified || !state.profile.email) return '';
  return `<div class="banner" role="status"><span>${i('ShieldCheck', 19)} ${tr('account.verify_banner')}</span><button class="link" data-action="resend">${tr('account.resend')}</button></div>`;
}

function scenarioCard(item, compact = false) {
  const difficulty = ['', 'Beginner', 'Intermediate', 'Advanced'][item.difficulty] || 'Intermediate';
  const dots = Array.from({ length: 3 }, (_, n) => `<span class="dot ${n < item.difficulty ? 'on' : ''}"></span>`).join('');
  return `<article class="panel scenario-card ${compact ? 'compact' : ''}">
    <div class="spread"><span class="eyebrow">${esc(item.role)}</span><span class="difficulty" title="${tr('practice.difficulty')}">${dots}<small>${tr('common.' + difficulty.toLowerCase())}</small></span></div>
    <h3>${esc(item.title)}</h3>
    <p>${esc(item.context)}</p>
    <div class="goal-line"><b>${tr('practice.goal_label')}</b><span>${esc(item.goal)}</span></div>
    <div class="actions"><button class="primary" data-scenario="${item.id}">${tr('practice.start')}${i('ArrowRight', 17)}</button></div>
  </article>`;
}

function home() {
  const scenarios = state.scenarios || [];
  const current = state.progress.current || 0;
  const nextScenario = scenarios[(state.progress.scenario_last ? scenarios.findIndex((item) => item.id === state.progress.scenario_last) + 1 : current) % scenarios.length] || scenarios[0];
  const lesson = state.lessons[current] || state.lessons[0];
  const due = Object.keys(state.progress.lessons || {}).filter((key) => record(key).due && record(key).due <= today());
  const doneToday = (state.progress.days || []).includes(today());
  const name = state.profile.display_name || state.profile.name;
  app.innerHTML = `${verifyBanner()}<div class="spread welcome"><div><h1>${name ? tr('home.hello', { name: esc(name) }) : tr('home.welcome')}</h1><p class="muted">${tr('home.today_body')}</p></div><div class="streak-big">${i('Flame', 24)}<b>${streak()}</b><span>${tr('home.streak')}</span></div></div>
  <div class="layout"><div class="stack">
    <section class="hero" aria-label="${tr('home.today_title')}">
      <div id="assistant-stage" class="assistant-stage"></div>
      <div class="heroText">
        <span class="eyebrow">${tr('home.today_title')}</span>
        <h2>${esc(nextScenario?.title || lesson?.title || tr('home.welcome'))}</h2>
        <p>${esc(nextScenario?.goal || tr('home.today_body'))}</p>
        <div class="actions">${go('practice/' + (nextScenario?.id || ''), tr('home.start_today'), 'primary')}${go('studio/' + nextScenario.id, i('Mic', 17) + tr('talk.start'), 'secondary')}<button class="link gesture-link" data-assistant="gesture">${tr('assistant.show_gesture')}</button></div>
      </div>
    </section>
    <div class="grid two">${weekPanel()}
      <div class="panel mission-card"><h3>${tr('home.mission')}</h3><p>${esc(nextScenario?.context || '')}</p><div class="facts">${(nextScenario?.facts || []).slice(0, 2).map((fact) => `<span>${i('Check', 15)} ${esc(fact)}</span>`).join('')}</div></div>
    </div>
    <div class="spread section"><h2>${tr('home.scenario_catalog')}</h2><span class="muted small">${tr('home.scenario_progress', { done: state.progress.scenarios?.length || 0, total: scenarios.length })}</span></div>
    <div class="grid three">${scenarios.slice(0, 3).map((item) => scenarioCard(item, true)).join('')}</div>
    <div class="spread section"><h2>${tr('home.quick')}</h2></div>
    <div class="grid three">
      <button class="panel quick-card" data-go="write"><span class="tile c0">${i('Pencil', 22)}</span><b>${tr('home.rehearse')}</b><small>${tr('home.rehearse_sub')}</small></button>
      <button class="panel quick-card" data-go="studio"><span class="tile c1">${i('Video', 22)}</span><b>${tr('home.camera')}</b><small>${tr('home.camera_sub')}</small></button>
      <button class="panel quick-card" data-go="people"><span class="tile c2">${i('Users', 22)}</span><b>${tr('home.coach')}</b><small>${tr('home.coach_sub')}</small></button>
    </div>
  </div>
  <aside class="stack">
    <div class="panel box"><div class="spread"><h3>${tr('home.focus_title')}</h3><span class="miniIcon">${i('Target', 20)}</span></div><p>${tr('home.focus_body')}</p>
      <div class="focus-row">${['structure', 'negotiation', 'delivery', 'presence'].map((focus) => `<button class="chip ${state.profile.focus === focus ? 'on' : ''}" data-focus="${focus}">${tr('studio.focus_' + focus)}</button>`).join('')}</div></div>
    <div class="panel box"><div class="spread"><h3>${tr('home.due')}</h3><span class="pill">${due.length}</span></div>${due.length ? due.slice(0, 3).map((key) => `<button class="due-row" data-go="lesson/${key}"><b>${esc(state.lessons[+key]?.title || '')}</b><small>${record(key).due || ''}</small></button>`).join('') : `<p>${tr('home.no_due')}</p>`}</div>
    <div class="panel box"><h3>${tr('progress.lessons')}</h3><div class="spread"><b>${completedLessons()} / ${state.lessons.length}</b><span class="muted small">${doneToday ? tr('home.goal_done') : tr('home.goal_pending')}</span></div>${meter(completedLessons(), state.lessons.length)}<div class="actions">${go('lesson/'+current,tr('talk.continue'),'secondary')}</div></div>
    ${state.profile.guest ? `<button class="save" data-account>${i('UserRound', 17)} ${tr('account.save_progress')}</button>` : ''}
    <p class="privacy-note">${i('ShieldCheck', 16)} ${tr('footer.privacy')}</p>
  </aside></div>`;
  mountHeroAssistant(nextScenario);
}

function mountHeroAssistant(scenarioItem) {
  const node = $('#assistant-stage');
  if (!node) return;
  assistantReady = true;
  mountAssistant(node, {
    motion: state.profile.motion === 'reduced' || window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ? 'reduced' : 'full',
    sound: state.profile.sound,
    lang,
    name: tr('assistant.name'),
    pauseLabel: tr('assistant.pause'),
    fallbackLabel: tr('assistant.fallback'),
    text: tr('assistant.greet')
  });
  setAssistant('greet');
  const play = document.createElement('button');
  play.className = 'mira-play';
  play.title = tr('talk.listen');
  play.setAttribute('aria-label', play.title);
  play.innerHTML = i('Play', 16);
  play.onclick = () => {
    if (play.dataset.active) { silence(); return; }
    const line = tr('assistant.greet') + ' ' + scenarioItem.title + '. ' + scenarioItem.goal;
    play.dataset.active = '1';
    play.innerHTML = 'Ⅱ';
    speak(line, lang, { done(reason) {
      delete play.dataset.active;
      play.innerHTML = i('Play', 16);
      setAssistant('idle', tr('assistant.greet'));
      if (reason === 'unavailable') toast(tr('talk.unavailable'));
    } });
  };
  node.append(play);
}

function mountMini(text, stateName) {
  const node = $('#assistant-mini');
  if (!node) return;
  assistantReady = true;
  mountAssistant(node, {
    motion: state.profile.motion === 'reduced' || window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ? 'reduced' : 'full',
    sound: state.profile.sound,
    lang,
    name: tr('assistant.name'),
    pauseLabel: tr('assistant.pause'),
    fallbackLabel: tr('assistant.fallback'),
    text
  });
  setAssistant(stateName, text);
}

function practice() {
  const items = state.scenarios || [];
  const filter = app.dataset.filter || 'all';
  const filtered = filter === 'all' ? items : items.filter((item) => String(item.difficulty) === filter);
  app.innerHTML = `${verifyBanner()}<div class="spread welcome"><div><h1>${tr('practice.title')}</h1><p class="muted">${tr('practice.subtitle')}</p></div></div>
  <div class="actions">${go('studio',i('Mic',17)+tr('talk.start'))}</div>
  <div class="filter-row" role="group" aria-label="${tr('practice.difficulty')}">${['all', '1', '2', '3'].map((value) => `<button class="chip ${filter === value ? 'on' : ''}" data-filter="${value}" aria-pressed="${filter === value}">${value === 'all' ? tr('common.all') : tr(['', 'common.beginner', 'common.intermediate', 'common.advanced'][+value])}</button>`).join('')}</div>
  <div class="grid three">${filtered.map((item) => scenarioCard(item)).join('')}</div>
  <div class="panel box write-cta"><div><h2>${tr('home.rehearse')}</h2><p>${tr('home.rehearse_sub')}</p></div>${go('write', tr('common.start'))}</div>`;
}

function scenarioPage(id) {
  const item = (state.scenarios || []).find((entry) => entry.id === id) || (state.scenarios || [])[0];
  if (!item) { app.innerHTML = `<p>${tr('common.error')}</p>`; return; }
  const existing = state.chat?.id === item.id ? state.chat : null;
  app.innerHTML = `${verifyBanner()}<div class="title"><button class="secondary" data-go="practice" aria-label="${tr('common.back')}">${i('ChevronLeft')}</button><h1>${esc(item.title)}</h1></div>
  <div class="layout"><div class="stack">
    <div class="panel detail-card"><div class="spread"><span class="eyebrow">${esc(item.role)}</span><span class="difficulty"><span class="dot"></span>${tr('common.' + ['', 'beginner', 'intermediate', 'advanced'][item.difficulty])}</span></div><p>${esc(item.context)}</p>
      <div class="goal-block"><b>${tr('practice.goal_label')}</b><p>${esc(item.goal)}</p></div>
      <h3>${tr('practice.constraints')}</h3><ul>${item.constraints.map((value) => `<li>${esc(value)}</li>`).join('')}</ul>
      <h3>${tr('practice.facts')}</h3><ul class="facts-list">${item.facts.map((value) => `<li>${i('Check', 15)} ${esc(value)}</li>`).join('')}</ul>
      <h3>${tr('practice.questions')}</h3><ol>${item.questions.map((value) => `<li>${esc(value)}</li>`).join('')}</ol>
    </div>
  </div><aside class="stack"><form id="brief" class="panel box"><h3>${tr('practice.brief')}</h3><p class="small">${tr('practice.brief_note')}</p>
    <label>${tr('practice.brief_company')}<input name="company" maxlength="80" placeholder="Northwind"></label>
    <label>${tr('practice.brief_product')}<input name="product" maxlength="80" placeholder="Supplier onboarding"></label>
    <label>${tr('practice.brief_buyer')}<input name="buyer" maxlength="80" value="${esc(item.role)}"></label>
    <label>${tr('practice.practice_language')}<select id="practice-language">${state.languages.map((language) => `<option value="${language.id}" ${language.id === state.profile.practice_language ? 'selected' : ''}>${language.name}</option>`).join('')}</select></label>
    <p class="small">${tr('practice.local_notice')}</p>
    <button class="primary" type="submit">${existing ? tr('home.continue') : tr('practice.start')}${i('ArrowRight', 17)}</button>
    ${go('studio/' + item.id, i('Mic',17) + tr('talk.start'),'secondary','type="button"')}
  </form></aside></div>`;
  const form = $('#brief');
  form.onsubmit = async (event) => {
    event.preventDefault();
    const brief = Object.fromEntries(new FormData(form));
    try {
      if (existing) { location.hash = 'chat/' + item.id; return; }
      const result = await api('chat', { command: 'start', scenario: item.id, brief, key: uid() });
      state.chat = result.chat;
      location.hash = 'chat/' + item.id;
    } catch (error) { toast(error.message); }
  };
  $('#practice-language').onchange = async (event) => {
    try {
      const result = await api('profile', { practice_language: event.target.value });
      state = result.state;
      localStorage.setItem('br.practice', state.profile.practice_language);
      toast(tr('common.saved'));
    } catch (error) { toast(error.message); }
  };
}

function turnLabel(role) {
  return { learner: tr('studio.role_learner'), buyer: tr('practice.buyer'), coach: tr('practice.coach'), seller: tr('practice.seller') }[role] || role;
}

function debriefBlock(chat) {
  const debrief = chat.debrief || {};
  const last = chat.attempts?.at(-1)?.rating;
  const axes = last ? Object.entries(last.axes).map(([key, value]) => `<div class="spread stat"><span>${tr('axis.' + key)}</span><b class="level ${value}">${tr('axis.' + value)}</b></div>`).join('') : '';
  return `<section class="panel debrief" aria-labelledby="debrief-title"><div class="spread"><h2 id="debrief-title">${tr('practice.debrief')}</h2><span class="pill">${tr('practice.local_rules')}</span></div>
    <p class="summary">${esc(debrief.summary || '')}</p>
    ${axes}
    <h3>${tr('practice.strengths')}</h3><ul class="advice-list">${(debrief.strengths || []).map((item) => `<li><b>${esc(item.title)}</b>${item.quote ? `<q>${esc(item.quote)}</q>` : ''}</li>`).join('') || `<li>${tr('progress.no_advice')}</li>`}</ul>
    <h3>${tr('practice.improvements')}</h3><ul class="advice-list">${(debrief.improvements || []).map((item) => `<li><b>${esc(item.title)}</b>${item.quote ? `<q>${esc(item.quote)}</q>` : ''}<small>${esc(item.why || '')}</small><span class="exercise">${i('Lightbulb', 15)} ${esc(item.exercise || '')}</span></li>`).join('') || `<li>${tr('progress.no_priority')}</li>`}</ul>
    <h3>${tr('practice.next_step')}</h3><p>${chat.next_step?.action ? `${esc(chat.next_step.action)} · ${esc(chat.next_step.owner || '—')} · ${esc(chat.next_step.due || '—')}` : tr('practice.none')} <span class="pill">${tr('practice.' + (chat.next_step?.status || 'none'))}</span></p>
    <div class="actions">${!chat.retried ? `<button class="secondary" data-cmd="retry">${tr('practice.retry')}</button>` : ''}${go('practice/' + chat.id, tr('practice.start'), 'secondary')}${go('progress', tr('nav.progress'), 'secondary')}</div>
    ${chat.retried ? `<p class="small">${tr('practice.done_note')}</p>` : ''}</section>`;
}

function chatPage(id) {
  const chat = state.chat?.id === id ? state.chat : null;
  if (!chat || !chat.id) {
    const item = (state.scenarios || []).find((entry) => entry.id === id);
    if (item) { scenarioPage(id); return; }
    app.innerHTML = `<p>${tr('errors.unavailable')}</p>`;
    return;
  }
  const started = chat.started ? new Date(chat.started).getTime() : null;
  const elapsed = started ? Math.max(0, Math.floor((Date.now() - started) / 1000)) : 0;
  const seconds = `${String(Math.floor(elapsed / 60)).padStart(2, '0')}:${String(elapsed % 60).padStart(2, '0')}`;
  app.innerHTML = `<div class="title"><button class="secondary" data-go="practice" aria-label="${tr('common.back')}">${i('ChevronLeft')}</button><h1>${esc(chat.meta?.title || '')}</h1><span class="pill">${tr('practice.local_rules')}</span></div>
  <div class="layout"><div class="stack"><div class="panel chat-panel">
    <div class="spread chat-head"><div><b>${tr('practice.turn', { n: Math.min(chat.attempts?.length || 0, 6), max: 6 })}</b><small>${tr('practice.local_notice')}</small></div><span class="timer" id="chat-timer">${seconds}</span></div>
    <div class="turns" role="log" aria-live="polite">${(chat.turns || []).map((turn) => `<div class="turn ${turn.role}"><small>${turnLabel(turn.role)}</small><p>${esc(turn.text)}</p></div>`).join('')}</div>
    ${chat.stage !== 'done' ? `<form id="say" class="say-form"><label class="sr-only" for="say-input">${tr('practice.input_placeholder')}</label><textarea id="say-input" rows="3" maxlength="600" placeholder="${tr('practice.input_placeholder')}"></textarea><div class="actions"><button class="primary" type="submit">${tr('practice.send')}${i('Send', 17)}</button><button class="secondary" type="button" data-cmd="coach">${tr('practice.hint')}</button>${chat.attempts?.length ? `<button class="secondary" type="button" data-cmd="finish">${tr('practice.finish')}</button>` : ''}<button class="link" type="button" data-cmd="reset">${tr('practice.reset')}</button></div>${chat.constraint ? `<p class="constraint">${i('Target', 16)} ${tr('practice.constraint_hint')}</p>` : ''}</form>` : ''}
    ${chat.stage === 'done' ? debriefBlock(chat) : ''}
  </div></div>
  <aside class="stack"><div class="panel box assistant-card"><h3>${tr('assistant.name')}</h3><div id="assistant-mini" class="assistant-mini"></div></div><div class="panel box"><h3>${tr('practice.goal_label')}</h3><p>${esc(chat.meta?.goal || '')}</p><h3>${tr('practice.facts')}</h3><ul class="facts-list">${(chat.meta?.facts || []).map((fact) => `<li>${i('Check', 14)} ${esc(fact)}</li>`).join('')}</ul></div>
  <div class="panel box"><h3>${tr('practice.constraints')}</h3><ul>${(chat.meta?.constraints || []).map((item) => `<li>${esc(item)}</li>`).join('')}</ul></div></aside></div>`;
  clearInterval(timerHandle);
  if (chat.stage !== 'done' && started) {
    timerHandle = setInterval(() => {
      const node = $('#chat-timer');
      if (!node) return;
      const value = Math.max(0, Math.floor((Date.now() - started) / 1000));
      node.textContent = `${String(Math.floor(value / 60)).padStart(2, '0')}:${String(value % 60).padStart(2, '0')}`;
    }, 1000);
  }
  const turnsNode = $('.turns');
  if (turnsNode) turnsNode.scrollTop = turnsNode.scrollHeight;
  const send = async (command, text = '') => {
    try {
      const result = await api('chat', { command, text, scenario: id, key: uid() });
      state.chat = result.chat;
      chatPage(id);
      if (command === 'say') setAssistant('listen');
      if (command === 'coach') setAssistant('hint', tr('assistant.hint'));
    } catch (error) { toast(error.message); }
  };
  const form = $('#say');
  if (form) {
    form.onsubmit = (event) => {
      event.preventDefault();
      const text = $('#say-input').value.trim();
      if (!text) { toast(tr('practice.empty')); return; }
      send('say', text);
    };
    $('#say-input').focus();
  }
  app.querySelectorAll('[data-cmd]').forEach((button) => {
    button.onclick = () => {
      const command = button.dataset.cmd;
      if (command === 'reset' && !confirm(tr('practice.reset') + '?')) return;
      send(command);
    };
  });
  mountMini(tr(chat.stage === 'done' ? 'assistant.celebrate' : 'assistant.listen'), chat.stage === 'done' ? 'celebrate' : 'listen');
}

async function lessonPage(index) {
  const meta = state.lessons[index];
  if (!meta) { app.innerHTML = `<p>${tr('errors.not_found')}</p>`; return; }
  if (!lessonData || lessonData.index !== index) {
    lessonData = await api('lesson', { index });
  }
  const item = state.progress.lessons?.[String(index)] || {};
  const step = Math.min(item.step || 0, 4);
  if ((item.step || 0) >= 5) {
    lessonDone(index);
    return;
  }
  const task = lessonData.items[step];
  app.innerHTML = `<div class="narrow"><div class="title"><button class="secondary" data-go="home" aria-label="${tr('common.back')}">${i('ChevronLeft')}</button><h1>${esc(lessonData.title)}</h1><span class="pill">${esc(lessonData.skill_name)}</span></div>
  <div class="panel box assistant-card lesson-assistant"><h3>${tr('assistant.name')}</h3><div id="assistant-mini" class="assistant-mini"></div></div>
  <div class="panel task"><div class="spread small"><b>${tr('lesson.task', { n: step + 1, total: 5 })}</b><span>${esc(lessonData.module_name)}</span></div>${meter(step, 5)}
    <div class="quote">${i('MessagesSquare')}<span>${esc(lessonData.line)}</span></div>
    ${lessonData.repeat ? `<p class="constraint">${i('Target', 16)} ${esc(lessonData.constraint)}</p>` : ''}
    <h2>${esc(task.prompt)}</h2>
    ${task.type === 'choice' ? `<div class="options">${task.options.map((option, n) => `<button type="button" class="option" data-choice="${n}" aria-pressed="false">${esc(option)}</button>`).join('')}</div>` : ''}
    ${task.type === 'order' ? `<p class="small">${tr('lesson.order_hint')}</p><output id="sequence" class="sequence">${tr('lesson.order_hint')}</output><div class="options">${task.fragments.map((fragment, n) => `<button type="button" class="option fragment" data-fragment="${n}" aria-pressed="false">${esc(fragment)}</button>`).join('')}</div>` : ''}
    ${task.type === 'text' ? `<form id="free"><label class="sr-only" for="free-text">${tr('lesson.free_prompt')}</label><textarea id="free-text" rows="5" maxlength="600" placeholder="${tr('lesson.answer_placeholder')}"></textarea><p class="small timer-line" id="lesson-timer">${tr('lesson.timer', { n: task.timer || 60 })}</p></form>` : ''}
    <div id="feedback" role="status" aria-live="polite"></div>
    <button id="submit" class="primary" ${task.type === 'text' ? '' : 'disabled'}>${tr('lesson.check')}${i('ArrowRight', 17)}</button>
  </div></div>`;
  const chosen = new Set();
  let elapsed = 0;
  let remaining = task.type === 'text' ? (task.timer || 60) : 0;
  let submitted = false;
  clearInterval(timerHandle);
  if (task.type === 'text') {
    const textarea = $('#free-text');
    textarea.focus();
    timerHandle = setInterval(() => {
      remaining -= 1;
      elapsed += 1;
      const node = $('#lesson-timer');
      if (node) node.textContent = tr('lesson.timer', { n: Math.max(0, remaining) });
      if (remaining <= 0) clearInterval(timerHandle);
    }, 1000);
  }
  app.querySelectorAll('[data-choice]').forEach((button) => {
    button.onclick = () => {
      app.querySelectorAll('[data-choice]').forEach((node) => { node.classList.remove('picked'); node.setAttribute('aria-pressed', 'false'); });
      button.classList.add('picked');
      button.setAttribute('aria-pressed', 'true');
      chosen.clear();
      chosen.add(+button.dataset.choice);
      $('#submit').disabled = false;
    };
  });
  app.querySelectorAll('[data-fragment]').forEach((button) => {
    button.onclick = () => {
      const value = +button.dataset.fragment;
      if (chosen.has(value)) { chosen.delete(value); button.classList.remove('picked'); button.setAttribute('aria-pressed', 'false'); }
      else { chosen.add(value); button.classList.add('picked'); button.setAttribute('aria-pressed', 'true'); }
      $('#sequence').textContent = [...chosen].map((index) => task.fragments[index]).join(' ') || tr('lesson.order_hint');
      $('#submit').disabled = chosen.size !== task.fragments.length;
    };
  });
  $('#submit').onclick = async () => {
    if (submitted) return;
    const payload = { index, step, key: uid(), elapsed };
    if (task.type === 'choice') payload.choice = [...chosen][0];
    if (task.type === 'order') payload.order = [...chosen];
    if (task.type === 'text') {
      payload.text = $('#free-text').value;
      if (!payload.text.trim()) { toast(tr('practice.empty')); return; }
    }
    submitted = true;
    $('#submit').disabled = true;
    try {
      const result = await api('course', payload);
      if (result.stale) { lessonData = null; lessonPage(index); return; }
      state.progress = result.progress;
      clearInterval(timerHandle);
      const feedback = $('#feedback');
      feedback.innerHTML = `<div class="feedback ${result.ok ? 'ok' : ''}"><b>${result.ok ? tr('lesson.correct') : tr('lesson.try_again')}</b><p>${esc(result.why)}</p>${result.ok ? '' : `<p class="small">${tr('lesson.why')}: ${esc(result.example)}</p>`}</div>`;
      if (result.done) {
        setAssistant('celebrate', tr('assistant.celebrate'));
        lessonDone(index);
        return;
      }
      const button = document.createElement('button');
      button.className = 'primary';
      button.textContent = result.ok ? tr('lesson.next') : tr('common.retry');
      button.onclick = () => { lessonData = null; lessonPage(index); };
      feedback.append(button);
      $('#submit').remove();
    } catch (error) {
      submitted = false;
      $('#submit').disabled = false;
      toast(error.message);
    }
  };
  mountMini(tr('assistant.think'), 'think');
}

function lessonDone(index) {
  const item = state.progress.lessons?.[String(index)] || {};
  const meta = state.lessons[index];
  const next = Math.min(index + 1, state.lessons.length - 1);
  app.innerHTML = `<div class="narrow"><div class="title"><button class="secondary" data-go="home" aria-label="${tr('common.back')}">${i('ChevronLeft')}</button><h1>${esc(meta?.title || '')}</h1></div>
  <div class="panel task center"><span class="tile c1">${i('Trophy', 30)}</span><h2>${tr('lesson.done')}</h2><p>${tr('lesson.score', { score: item.score || 100 })}</p>${meter(item.score || 100, 100)}
    <div class="spread stat"><span>${tr('lesson.mastery')}</span><b>${item.mastery || 1} / 3</b></div><div class="spread stat"><span>${tr('lesson.due', { date: item.due || '' })}</span><b>${item.runs || 1}×</b></div>
    <div class="actions">${go('lesson/' + next, tr('lesson.next'))}${go('progress', tr('nav.progress'), 'secondary')}${go('practice', tr('practice.title'), 'secondary')}</div>
  </div></div>`;
  setAssistant('celebrate', tr('assistant.celebrate'));
}

function reportCard(report, index, reports) {
  const analysis = report.analysis || {};
  const counts = analysis.metrics || {};
  const channelLabel = (key, value) => `<span class="channel ${value}">${tr('progress.channel_' + key)}: ${tr('common.' + value)}</span>`;
  const rows = [
    ['words', tr(report.language==='zh'?'talk.characters':'progress.words'), counts.words],
    ['wpm', tr('progress.wpm'), counts.wpm],
    ['pauses', tr('progress.pauses'), counts.pauses],
    ['fillers', tr('progress.fillers'), counts.fillers],
    ['examples', tr('progress.examples'), counts.examples],
    ['questions', tr('progress.questions'), counts.questions],
    ['face', tr('progress.face'), counts.frames ? Math.round((counts.face || 0) / counts.frames * 100) + '%' : null],
    ['hands', tr('progress.hands'), counts.hands ? tr('common.available') : null],
    ['pulse_value', tr('progress.pulse_value'), report.analysis?.metrics?.pulse]
  ].filter(([, , value]) => value !== null && value !== undefined && value !== '');
  const compare = analysis.compare?.available ? `<p class="small">${analysis.compare.comparable ? tr('progress.compare') : tr('progress.not_comparable')} ${Object.entries(analysis.compare.deltas || {}).map(([key, value]) => `${tr('progress.' + key)} ${value > 0 ? '+' : ''}${value}`).join(' · ')}</p>` : '';
  return `<article class="panel report-card"><div class="spread"><div><span class="eyebrow">${tr('mode.' + report.mode_key)}</span><h3>${fmt(report.created, { day: 'numeric', month: 'short', year: 'numeric' })}</h3></div><button class="icon-button" data-del="${report.id}" aria-label="${tr('common.delete')}">${i('Trash2', 18)}</button></div>
    <p class="summary">${esc(analysis.summary || '')}</p>
    <div class="channels">${Object.entries(analysis.channels || {}).map(([key, value]) => channelLabel(key, value)).join('')}</div>
    <div class="metrics-grid">${rows.map(([key, label, value]) => `<div class="stat"><span>${label}</span><b>${typeof value === 'number' ? number(value) : esc(value)}</b></div>`).join('')}</div>
    ${compare}
    <h3>${tr('practice.strengths')}</h3><ul class="advice-list">${(analysis.strengths || []).map((item) => `<li><b>${esc(item.title)}</b>${item.quote ? `<q>${esc(item.quote)}</q>` : ''}${item.start_ms !== null && item.start_ms !== undefined ? `<small>${tr('progress.interval')}: ${formatMs(item.start_ms)}–${formatMs(item.end_ms)}</small>` : ''}</li>`).join('') || `<li>${tr('progress.no_advice')}</li>`}</ul>
    <h3>${tr('practice.improvements')}</h3><ul class="advice-list">${(analysis.improvements || []).map((item) => `<li><b>${esc(item.title)}</b>${item.quote ? `<q>${esc(item.quote)}</q>` : ''}<small>${esc(item.why || '')}</small><span class="exercise">${i('Lightbulb', 15)} ${esc(item.exercise || '')}</span>${item.start_ms !== null && item.start_ms !== undefined ? `<small>${tr('progress.interval')}: ${formatMs(item.start_ms)}–${formatMs(item.end_ms)} · ${tr('progress.source')}: ${esc(item.source || '')} · ${tr('progress.confidence')}: ${esc(item.confidence || '')}</small>` : ''}</li>`).join('') || `<li>${tr('progress.no_priority')}</li>`}</ul>
    <h3>${tr('progress.week_plan')}</h3><ol class="plan">${(analysis.plan || []).map((item) => `<li><b>${tr('common.today')} +${item.day}</b> ${esc(item.title)}<small>${esc(item.exercise)}</small></li>`).join('')}</ol>
    ${analysis.limits?.length ? `<p class="small">${analysis.limits.map(esc).join(' ')}</p>` : ''}
    ${state.scenarios.some(s=>s.id===report.scenario)?go('studio/'+report.scenario,tr('talk.again'),'secondary'):''}
    ${report.transcript ? transcriptBlock(report) : ''}
    ${report.transcript ? `<div class="actions"><a class="secondary link-button" href="/transcript/${report.id}/txt">${tr('progress.export_txt')}</a><a class="secondary link-button" href="/transcript/${report.id}/json">${tr('progress.export_json')}</a></div>` : ''}
  </article>`;
}

function formatMs(value) {
  if (value === null || value === undefined) return '—';
  const seconds = Math.max(0, Math.round(value / 1000));
  return `${String(Math.floor(seconds / 60)).padStart(2, '0')}:${String(seconds % 60).padStart(2, '0')}`;
}

function transcriptBlock(report) {
  return `<details class="transcript"><summary>${tr('progress.transcript')} ${i('ChevronDown', 16)}</summary><p class="small">${tr('studio.transcript_note')}</p>
    ${report.transcript.segments.map((segment) => `<div class="segment"><span class="seg-time">${segment.start_ms !== null ? formatMs(segment.start_ms) : '—'}</span><span class="seg-role">${turnLabel(segment.role)}</span><textarea rows="2" data-segment="${segment.id}" maxlength="6000" aria-label="${tr('progress.transcript')}">${esc(segment.text)}</textarea><button class="link" data-save-segment="${segment.id}">${tr('common.save')}</button><small>${segment.precision === 'none' ? tr('progress.precision_none') : tr('progress.precision_segment')}${segment.edited_by ? ' · ' + tr('progress.edit_author') : ''}</small></div>`).join('')}
  </details>`;
}

function progressPage() {
  const reports = state.reports || [];
  app.innerHTML = `${verifyBanner()}<div class="spread welcome"><div><h1>${tr('progress.title')}</h1><p class="muted">${tr('progress.lessons')}: ${completedLessons()} / ${state.lessons.length}</p></div></div>
  <div class="layout"><div class="stack">
    <div class="panel box"><div class="spread"><h2>${tr('progress.lessons')}</h2><b>${completedLessons()} / ${state.lessons.length}</b></div>${meter(completedLessons(), state.lessons.length)}<div class="module-row">${state.modules.map((module, index) => `<span class="pill">${index + 1}. ${esc(module.name)}</span>`).join('')}</div></div>
    <div class="spread section"><h2>${tr('progress.reports')}</h2><span class="muted small">${reports.length}</span></div>
    ${reports.length ? reports.map((report, index) => reportCard(report, index, reports)).join('') : `<div class="panel box empty"><p>${tr('progress.no_reports')}</p>${go('studio', tr('home.camera'))}</div>`}
  </div><aside class="stack">
    ${weekPanel()}
    <div class="panel box"><h3>${tr('progress.week_plan')}</h3>${(state.exercises || []).length ? state.exercises.map((item) => `<div class="exercise-row"><span class="${item.done ? 'done' : ''}">${item.done ? i('Check', 15) : i('Target', 15)} ${esc(item.title_key.startsWith('lesson:') ? (state.lessons[+item.title_key.split(':')[1]]?.title || item.title_key) : item.title_key)}</span>${item.done ? '' : `<button class="link" data-exercise="${esc(item.key)}">${tr('common.confirm')}</button>`}</div>`).join('') : `<p>${tr('progress.no_exercises')}</p>`}</div>
    <div class="panel box"><h3>${tr('account.goal')}</h3><p>${esc(state.profile.goal || tr('account.goal_placeholder'))}</p><button class="link" data-account>${tr('common.settings')}</button></div>
  </aside></div>`;
  app.querySelectorAll('[data-del]').forEach((button) => {
    button.onclick = async () => {
      if (!confirm(tr('progress.delete_confirm'))) return;
      try { state = await api('remove', { id: +button.dataset.del }); progressPage(); }
      catch (error) { toast(error.message); }
    };
  });
  app.querySelectorAll('[data-save-segment]').forEach((button) => {
    button.onclick = async () => {
      const id = +button.dataset.saveSegment;
      const field = app.querySelector(`[data-segment="${id}"]`);
      try {
        state = await api('transcript_edit', { segment: id, text: field.value });
        progressPage();
        toast(tr('progress.edit_saved'));
      } catch (error) { toast(error.message); }
    };
  });
  app.querySelectorAll('[data-exercise]').forEach((button) => {
    button.onclick = async () => {
      try { state = await api('exercise_done', { key: button.dataset.exercise }); progressPage(); }
      catch (error) { toast(error.message); }
    };
  });
  setAssistant('idle', tr('assistant.idle'));
}

async function peoplePage() {
  if (!calendar) calendar = await api('calendar');
  const { coaches, slots, meetings, notices } = calendar;
  const labels = { held: 'booking.held', confirmed: 'booking.confirmed', completed: 'booking.completed', cancelled: 'booking.cancelled', rescheduled: 'booking.rescheduled', expired: 'booking.expired', no_show: 'booking.no_show', technical_failure: 'booking.technical' };
  app.innerHTML = `${verifyBanner()}<div class="spread welcome"><div><h1>${tr('booking.title')}</h1><p class="muted">${tr('booking.zone', { zone: state.profile.zone })}</p></div></div>
  <div class="layout"><div class="stack">
    <div class="grid two">${coaches.map((coach) => `<div class="panel box"><div class="spread"><h2>${esc(coach.name)} ${i('BadgeCheck', 19)}</h2><span class="pill">${esc(coach.languages)}</span></div><p>${esc(coach.bio)}</p><h3>${tr('booking.slots')}</h3><div class="actions">${slots.filter((slot) => slot.coach_id === coach.id).map((slot) => `<button class="secondary" data-slot="${slot.id}" data-own="${calendar.coach === coach.id}">${fmt(slot.start, { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })}${calendar.coach === coach.id ? ' ×' : ''}</button>`).join('') || `<span class="muted">${tr('booking.no_slots')}</span>`}</div></div>`).join('') || `<div class="panel box empty"><span class="tile c0">${i('CalendarDays', 24)}</span><h2>${tr('booking.empty')}</h2>${go('studio', tr('home.camera'))}</div>`}</div>
    ${moveFrom ? `<div class="banner">${tr('booking.move')} · #${moveFrom}<button class="link" data-cancel-move>${tr('common.cancel')}</button></div>` : ''}
    <div class="stack">${meetings.map((meeting) => `<section class="panel box meeting-card"><div class="spread"><small>${tr(labels[meeting.state] || 'errors.unavailable')} · #${meeting.id}</small><span>${meeting.hosting ? tr('booking.host') : tr('booking.student')}</span></div><h3>${fmt(meeting.start, { weekday: 'long', day: 'numeric', month: 'long', hour: '2-digit', minute: '2-digit' })}</h3><p>${esc(meeting.topic || tr('studio.meeting_topic'))}</p>
      <div class="actions">
        ${meeting.state === 'held' && !meeting.hosting ? `<button class="primary" data-act="confirm" data-id="${meeting.id}">${tr('booking.confirm')}</button>` : ''}
        ${meeting.state === 'confirmed' ? `${new Date(meeting.start) <= new Date(Date.now() + 10 * 60000) ? go('live/' + meeting.id, tr('booking.join')) : ''}${new Date(meeting.start) > new Date() && !meeting.hosting ? `<button class="secondary" data-act="move" data-id="${meeting.id}">${tr('booking.move')}</button>` : ''}${new Date(meeting.start) <= new Date() && !meeting.confirmed ? `<button class="secondary" data-act="attend" data-id="${meeting.id}">${tr('booking.attend')}</button>` : ''}` : ''}
        ${['confirmed', 'held'].includes(meeting.state) && new Date(meeting.start) > new Date() ? `<button class="link" data-act="cancel" data-id="${meeting.id}">${tr('booking.cancel')}</button>` : ''}
        ${meeting.state === 'confirmed' ? `<a class="link" href="${meeting.ics}">${tr('booking.ics')}</a>` : ''}
      </div>
      ${meeting.notes ? `<p class="coach-note">${esc(meeting.notes)}</p>${meeting.lesson !== null ? go('lesson/' + meeting.lesson, state.lessons[meeting.lesson]?.title || '', 'secondary') : ''}` : ''}
      ${meeting.state === 'completed' && meeting.hosting ? `<form id="assign-${meeting.id}" class="assign"><label>${tr('booking.notes')}<textarea name="notes" maxlength="800" rows="3"></textarea></label><label>${tr('booking.assign')}<select name="lesson">${state.lessons.map((lesson) => `<option value="${lesson.index}">${esc(lesson.title)}</option>`).join('')}</select></label><button class="primary" type="submit">${tr('booking.assign')}</button></form>` : ''}
      ${meeting.hosting && ['confirmed', 'completed'].includes(meeting.state) ? `<div class="actions outcome-row">${['completed', 'no_show', 'technical_failure'].map((outcome) => `<button class="chip" data-outcome="${outcome}" data-id="${meeting.id}">${tr('booking.' + (outcome === 'technical_failure' ? 'technical' : outcome))}</button>`).join('')}</div>` : ''}
    </section>`).join('') || `<div class="panel box empty"><p>${tr('booking.no_slots')}</p></div>`}</div>
  </div><aside class="stack">
    <div class="panel box"><h3>${tr('booking.notices')}</h3>${notices?.length ? notices.map((notice) => `<p class="notice ${notice.read ? '' : 'unread'}">${esc(notice.message)}</p>`).join('') : `<p>${tr('booking.no_notices')}</p>`}<button class="link" data-notices-read>${tr('common.confirm')}</button></div>
    ${calendar.coach ? `<form id="publish" class="panel box"><h3>${tr('booking.publish')}</h3><p class="small">${tr('booking.publish_hint')}</p><label>${tr('booking.slots')}<input name="time" type="datetime-local" required></label><button class="primary" type="submit">${tr('common.save')}</button></form>` : ''}
    <p class="privacy-note">${tr('booking.confirm_note')}</p>
  </aside></div>`;
  app.querySelectorAll('[data-slot]').forEach((button) => {
    button.onclick = () => {
      if (!state.profile.name && state.profile.guest) return openAccount('register');
      if (button.dataset.own === 'true') {
        booking('publish', { remove: +button.dataset.slot });
        return;
      }
      openBooking(+button.dataset.slot);
    };
  });
  app.querySelectorAll('[data-act]').forEach((button) => {
    button.onclick = () => {
      const action = button.dataset.act;
      const id = +button.dataset.id;
      if (action === 'move') { moveFrom = id; peoplePage(); return; }
      if (action === 'cancel' && !confirm(tr('booking.cancel') + '?')) return;
      booking(action, { id });
    };
  });
  app.querySelectorAll('[data-outcome]').forEach((button) => {
    button.onclick = () => booking('outcome', { id: +button.dataset.id, outcome: button.dataset.outcome });
  });
  const publish = $('#publish');
  if (publish) publish.onsubmit = (event) => {
    event.preventDefault();
    booking('publish', { start: new Date(event.target.time.value).toISOString() });
  };
  app.querySelectorAll('form[id^="assign-"]').forEach((form) => {
    form.onsubmit = (event) => {
      event.preventDefault();
      booking('assign', {
        id: +form.id.split('-')[1],
        notes: form.notes.value,
        lesson: +form.lesson.value
      });
    };
  });
  app.querySelector('[data-cancel-move]')?.addEventListener('click', () => { moveFrom = null; peoplePage(); });
  app.querySelector('[data-notices-read]')?.addEventListener('click', async () => { state = await api('notices_read'); calendar = await api('calendar'); peoplePage(); });
}

async function booking(action, data) {
  try {
    calendar = await api('booking', { action, ...data });
    moveFrom = null;
    await peoplePage();
  } catch (error) { toast(error.message); }
}

function openBooking(slot) {
  dialog.innerHTML = `<div class="spread"><h2>${tr('booking.topic')}</h2><button id="close" aria-label="${tr('common.close_dialog')}">${i('X')}</button></div><form id="hold"><label>${tr('booking.topic')}<input name="topic" maxlength="220" placeholder="${tr('booking.topic_placeholder')}" required></label><p class="small">${tr('booking.confirm_note')}</p><button class="primary">${tr('booking.hold')}</button></form>`;
  dialog.showModal();
  $('#close').onclick = () => dialog.close();
  $('#hold').onsubmit = async (event) => {
    event.preventDefault();
    dialog.close();
    await booking('hold', { slot, topic: event.target.topic.value, previous: moveFrom });
  };
}

async function writePage() {
  app.innerHTML = `${verifyBanner()}<div class="narrow"><div class="title"><button class="secondary" data-go="practice" aria-label="${tr('common.back')}">${i('ChevronLeft')}</button><h1>${tr('home.rehearse')}</h1></div>
  <form id="write-form" class="panel box"><p>${tr('practice.local_notice')}</p>
    <label>${tr('studio.mode')}<select name="mode_key">${['pitch', 'presentation', 'qa', 'discovery', 'negotiation'].map((mode) => `<option value="${mode}">${tr('mode.' + mode)}</option>`).join('')}</select></label>
    <label>${tr('studio.goal')}<input name="goal" maxlength="200" value="${esc(state.profile.goal || '')}"></label>
    <label>${tr('lesson.free_prompt')}<textarea name="text" rows="8" maxlength="6000" placeholder="${tr('lesson.answer_placeholder')}" required></textarea></label>
    <label class="check"><input type="checkbox" name="consent">${tr('studio.consent_transcript')}</label>
    <p class="small">${tr('studio.consent_note')} ${tr('studio.transcript_ttl', { n: state.features.transcript_ttl_days })}</p><button class="primary" type="submit">${tr('studio.start')}${i('ArrowRight', 17)}</button></form></div>`;
  const form = $('#write-form');
  form.onsubmit = async (event) => {
    event.preventDefault();
    const data = new FormData(form);
    const text = String(data.get('text') || '').trim();
    if (!text) return;
    const words = text.split(/\s+/).length;
    const segments = text.split(/\n+/).filter(Boolean).map((part) => ({
      role: 'learner',
      text: part.trim(),
      precision: 'none'
    }));
    const report = {
      mode_key: data.get('mode_key'),
      seconds: 60,
      goal: data.get('goal'),
      counts: { words, voice: 0 },
      segments,
      consent: { transcript: !!data.get('consent'), analysis: true, cloud: false },
      text_input: true
    };
    try {
      state = await api('practice', { key: uid(), report });
      location.hash = 'progress';
      toast(tr('studio.report_saved'));
    } catch (error) { toast(error.message); }
  };
}

function openLanguage() {
  dialog.innerHTML = `<div class="spread"><h2>${tr('common.settings')}</h2><button id="close" aria-label="${tr('common.close_dialog')}">${i('X')}</button></div><form id="lang-form"><label>${tr('common.language')}<select name="language">${state.languages.map((item) => `<option value="${item.id}" ${item.id === state.profile.language ? 'selected' : ''}>${item.name}</option>`).join('')}</select></label><label>${tr('common.practice_language')}<select name="practice_language">${state.languages.map((item) => `<option value="${item.id}" ${item.id === state.profile.practice_language ? 'selected' : ''}>${item.name}</option>`).join('')}</select></label><p class="small">${tr('account.language_note')}</p><button class="primary">${tr('common.save')}</button></form>`;
  dialog.showModal();
  $('#close').onclick = () => dialog.close();
  $('#lang-form').onsubmit = async (event) => {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(event.target));
    try {
      const result = await api('profile', data);
      state = result.state;
      lang = state.profile.language;
      localStorage.setItem('br.lang', lang);
      localStorage.setItem('br.practice', state.profile.practice_language);
      await loadLocale(lang);
      dialog.close();
      render();
    } catch (error) { toast(error.message); }
  };
}

function openAccount(mode = null) {
  if (!mode) mode = state.profile.guest ? 'register' : 'login';
  if (mode === 'profile' && state.profile.guest) mode = 'register';
  if (state.profile.name && !state.profile.guest && mode === 'login') mode = 'profile';
  if (state.profile.guest && mode === 'profile') mode = 'register';
  const isProfile = mode === 'profile';
  const messages = { login: 'account.login', register: 'account.register', forgot: 'account.forgot', profile: 'account.profile' };
  dialog.innerHTML = `<div class="spread"><h2>${tr(messages[mode] || 'account.title')}</h2><button id="close" aria-label="${tr('common.close_dialog')}">${i('X')}</button></div>
  ${mode === 'login' ? `<form id="auth"><label>${tr('account.email')}<input name="email" type="email" autocomplete="email" required></label><label>${tr('account.password')}<input name="password" type="password" autocomplete="current-password" required></label><p class="error" role="alert"></p><button class="primary">${tr('account.login')}</button><div class="actions"><button type="button" class="link" data-mode="forgot">${tr('account.forgot')}</button><button type="button" class="link" data-mode="register">${tr('account.register')}</button></div></form>` : ''}
  ${mode === 'register' ? `<p class="small">${tr('account.guest_note')}</p><form id="auth"><label>${tr('account.name')}<input name="name" maxlength="80" autocomplete="name" required></label><label>${tr('account.email')}<input name="email" type="email" autocomplete="email" required></label><label>${tr('account.password')}<input name="password" type="password" minlength="10" autocomplete="new-password" required></label><label>${tr('account.password2')}<input name="password2" type="password" minlength="10" autocomplete="new-password" required></label><p class="small">${tr('account.password_rules')}</p><p class="error" role="alert"></p><button class="primary">${tr('account.register')}</button><button type="button" class="link" data-mode="login">${tr('account.login')}</button></form>` : ''}
  ${mode === 'forgot' ? `<form id="auth"><p>${tr('account.reset_sent')}</p><label>${tr('account.email')}<input name="email" type="email" autocomplete="email" required></label><p class="error" role="alert"></p><button class="primary">${tr('account.reset')}</button><button type="button" class="link" data-mode="login">${tr('account.login')}</button></form>` : ''}
  ${isProfile ? `<form id="profile-form"><div class="spread"><h3>${tr('account.profile')}</h3><span class="pill">${state.profile.guest ? tr('account.unverified') : state.profile.email_verified ? tr('account.verified') : tr('account.unverified')}</span></div>
    <label>${tr('account.name')}<input name="display_name" maxlength="80" value="${esc(state.profile.display_name || '')}"></label><label>${tr('account.goal')}<input name="goal" maxlength="100" value="${esc(state.profile.goal || '')}" placeholder="${tr('account.goal_placeholder')}"></label>
    <label>${tr('common.language')}<select name="language">${state.languages.map((language) => `<option value="${language.id}" ${language.id === state.profile.language ? 'selected' : ''}>${language.name}</option>`).join('')}</select></label>
    <label>${tr('common.practice_language')}<select name="practice_language">${state.languages.map((language) => `<option value="${language.id}" ${language.id === state.profile.practice_language ? 'selected' : ''}>${language.name}</option>`).join('')}</select></label>
    <label>${tr('studio.focus')}<select name="focus">${['', 'structure', 'negotiation', 'delivery', 'presence'].map((focus) => `<option value="${focus}" ${state.profile.focus === focus ? 'selected' : ''}>${focus ? tr('studio.focus_' + focus) : tr('common.not_available')}</option>`).join('')}</select></label>
    <label class="check"><input type="checkbox" name="motion" ${state.profile.motion === 'reduced' ? 'checked' : ''}>${tr('assistant.reduced')}</label>
    <label class="check"><input type="checkbox" name="sound" ${state.profile.sound ? 'checked' : ''}>${tr('assistant.sound')}</label>
    <div class="actions"><button class="primary">${tr('common.save')}</button><button type="button" class="link" id="logout">${tr('account.logout')}</button></div></form>
    <hr><h3>${tr('account.change_email')}</h3><form id="change-email"><label>${tr('account.current_password')}<input name="password" type="password" autocomplete="current-password" required></label><label>${tr('account.email')}<input name="new_email" type="email" required></label><button class="secondary">${tr('account.change_email')}</button></form>
    <hr><h3>${tr('account.delete')}</h3><p class="small">${tr('account.delete_warning')}</p><form id="delete-form"><label>${tr('account.current_password')}<input name="password" type="password" required></label><label>${tr('account.delete_type')}<input name="confirm" required pattern="DELETE"></label><button class="danger">${tr('account.delete')}</button></form>` : ''}`;
  dialog.showModal();
  $('#close').onclick = () => dialog.close();
  dialog.querySelectorAll('[data-mode]').forEach((button) => { button.onclick = () => openAccount(button.dataset.mode); });
  const auth = $('#auth');
  if (auth) auth.onsubmit = async (event) => {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(auth));
    try {
      if (mode === 'login') state = await api('login', data);
      else if (mode === 'register') {
        const result = await api('register', { ...data, practice_language: state.profile.practice_language });
        state = result;
        toast(result.mail_state === 'sent' ? tr('account.verify_sent') : tr('account.mail_unconfigured'));
      } else {
        const result = await api('forgot', data);
        toast(result.message || tr('account.reset_sent'));
        dialog.close();
        return;
      }
      lang = state.profile.language;
      localStorage.setItem('br.lang', lang);
      localStorage.setItem('br.practice', state.profile.practice_language || 'en');
      await loadLocale(lang);
      dialog.close();
      render();
    } catch (error) {
      const node = auth.querySelector('.error');
      if (node) node.textContent = error.message;
    }
  };
  const profile = $('#profile-form');
  if (profile) profile.onsubmit = async (event) => {
    event.preventDefault();
    const data = Object.fromEntries(new FormData(profile));
    data.motion = profile.motion.checked ? 'reduced' : 'full';
    data.sound = profile.sound.checked;
    try {
      const result = await api('profile', data);
      state = result.state;
      lang = state.profile.language;
      localStorage.setItem('br.lang', lang);
      localStorage.setItem('br.practice', state.profile.practice_language || 'en');
      await loadLocale(lang);
      dialog.close();
      render();
    } catch (error) { toast(error.message); }
  };
  const change = $('#change-email');
  if (change) change.onsubmit = async (event) => {
    event.preventDefault();
    try {
      const result = await api('change_email', Object.fromEntries(new FormData(change)));
      toast(result.message || tr('account.verify_sent'));
    } catch (error) { toast(error.message); }
  };
  const remove = $('#delete-form');
  if (remove) remove.onsubmit = async (event) => {
    event.preventDefault();
    if (!confirm(tr('account.delete_warning'))) return;
    try {
      await api('delete_account', Object.fromEntries(new FormData(remove)));
      location.href = '/';
    } catch (error) { toast(error.message); }
  };
  const logout = $('#logout');
  if (logout) logout.onclick = async () => {
    try { await api('logout'); location.href = '/'; } catch (error) { toast(error.message); }
  };
}

async function saveReport(report, key) {
  state = await api('practice', { key, report });
  location.hash = 'progress';
  toast(tr('studio.report_saved'));
}

async function render() {
  silence();
  stopStudio();
  stopAssistant();
  assistantReady = false;
  clearInterval(timerHandle);
  const [raw, value] = location.hash.slice(1).split('/');
  page = raw || 'home';
  arg = value || '';
  header();
  window.scrollTo(0, 0);
  if (page === 'home') home();
  else if (page === 'practice' && arg) scenarioPage(arg);
  else if (page === 'practice') practice();
  else if (page === 'scenario') scenarioPage(arg);
  else if (page === 'lesson') await lessonPage(+arg);
  else if (page === 'chat') chatPage(arg);
  else if (page === 'write') writePage();
  else if (page === 'progress') progressPage();
  else if (page === 'people') await peoplePage();
  else if (page === 'studio' || page === 'video') {
    lessonData = null;
    studio(app, state, null, arg, saveReport);
  } else if (page === 'live') {
    if (!calendar) calendar = await api('calendar');
    const meeting = calendar.meetings.find((item) => item.id === +arg && item.state === 'confirmed');
    if (meeting) studio(app, state, meeting, null, saveReport);
    else { app.innerHTML = `<div class="title"><button class="secondary" data-go="people">${i('ChevronLeft')}</button><h1>${tr('errors.not_found')}</h1></div>`; }
  } else if (page === 'account') { home(); openAccount('profile'); }
  else home();
}

document.addEventListener('click', (event) => {
  const button = event.target.closest('button, a');
  if (!button) return;
  if (button.dataset.go) {
    if (location.hash === '#' + button.dataset.go) render().catch(showError);
    else location.hash = button.dataset.go;
    return;
  }
  if (button.dataset.action === 'resend') {
    api('resend').then((result) => { toast(result.message || tr('account.verify_sent')); }).catch(showError);
    return;
  }
  if (button.hasAttribute('data-language')) { openLanguage(); return; }
  if (button.hasAttribute('data-account')) { openAccount(); return; }
  if (button.dataset.assistant === 'gesture') {
    const line = tr('assistant.gesture');
    setAssistant('gesture', line);
    if (state.profile.sound) speak(line, lang, {done: () => setAssistant('gesture', line)});
    return;
  }
  if (button.dataset.scenario) { location.hash = 'practice/' + button.dataset.scenario; return; }
  if (button.dataset.filter) { app.dataset.filter = button.dataset.filter; practice(); return; }
  if (button.dataset.focus) {
    api('profile', { focus: button.dataset.focus }).then((result) => { state = result.state; home(); }).catch(showError);
  }
});

document.addEventListener('submit', (event) => {
  if (event.target.matches('form[data-noop]')) event.preventDefault();
});

function showError(error) {
  toast(error.message || tr('common.error'));
}

window.addEventListener('hashchange', () => render().catch(showError));
window.addEventListener('pagehide', () => { silence(); stopStudio(); stopAssistant(); });

async function boot() {
  initial = JSON.parse(document.getElementById('initial-data')?.textContent || '{}');
  lang = localStorage.getItem('br.lang') || (['ru','en','es','kk','zh'].includes(navigator.language.split('-')[0]) ? navigator.language.split('-')[0] : initial.language) || 'en';
  await loadLocale(lang);
  const zone = Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC';
  const practice = localStorage.getItem('br.practice') || lang;
  try {
    state = await api('init', { zone, language_hint: lang, practice_language_hint: practice });
    lang = state.profile.language || lang;
    localStorage.setItem('br.lang', lang);
    localStorage.setItem('br.practice', state.profile.practice_language || 'en');
    await loadLocale(lang);
  } catch (error) {
    app.innerHTML = `<div class="panel box"><p>${esc(error.message)}</p><button class="primary" onclick="location.reload()">${tr('common.retry')}</button></div>`;
    return;
  }
  render().catch(showError);
}

boot();