import { formats, localQuestion, speak, silence } from './speaker.js';
import { api, esc, i, toast, tr, uid } from './app.js';
import { assistantState, mountAssistant, stopAssistant } from './assistant.js';

let cleanup = null;
export function stopStudio() {
  cleanup?.();
  cleanup = null;
}

const $ = (selector, root = document) => root.querySelector(selector);
const langTag = { en: 'en-US', ru: 'ru-RU', zh: 'zh-CN', es: 'es-ES', kk: 'kk-KZ' };
const modes = ['pitch', 'presentation', 'qa', 'discovery', 'negotiation'];

function audioMetrics(stream, counts, elapsed, ignored) {
  const Context = window.AudioContext || window.webkitAudioContext;
  if (!Context) return () => {};
  const context = new Context();
  const node = context.createAnalyser();
  node.fftSize = 2048;
  context.createMediaStreamSource(stream).connect(node);
  const wave = new Float32Array(node.fftSize);
  const bins = new Uint8Array(node.frequencyBinCount);
  let last = null;
  let samples = 0;
  let pitched = 0;
  const timer = setInterval(() => {
    if (ignored() || !stream.getAudioTracks()[0]?.enabled) {last=null; return;}
    node.getFloatTimeDomainData(wave);
    const rms = Math.sqrt(wave.reduce((sum, value) => sum + value * value, 0) / wave.length);
    if (rms < 0.018) return;
    counts.voice = 1;
    const second = elapsed();
    if (last !== null && second - last >= 1.5) {
      counts.pauses = (counts.pauses || 0) + 1;
      counts.pauseTime = Math.round(last * 10) / 10;
      counts.pauseMarks = [...(counts.pauseMarks || []), [Math.round(last * 1000), Math.round(second * 1000)]].slice(-20);
    }
    last = second;
    samples += 1;
    node.getByteFrequencyData(bins);
    const total = Math.max(1, bins.reduce((sum, value) => sum + value, 0));
    const center = bins.reduce((sum, value, index) => sum + value * index, 0) / total * context.sampleRate / node.fftSize;
    counts.brightness = ((counts.brightness || 0) * (samples - 1) + center) / samples;
    counts.volume = ((counts.volume || 0) * (samples - 1) + rms) / samples;
    let best = 0.67;
    let lag = 0;
    for (let offset = Math.floor(context.sampleRate / 400); offset < Math.min(900, context.sampleRate / 75); offset += 2) {
      let dot = 0;
      let energy = 0;
      for (let index = 0; index < wave.length - offset; index += 4) {
        dot += wave[index] * wave[index + offset];
        energy += wave[index] ** 2 + wave[index + offset] ** 2;
      }
      const correlation = 2 * dot / energy;
      if (correlation > best) { best = correlation; lag = offset; }
    }
    if (lag) counts.pitch = ((counts.pitch || 0) * pitched + context.sampleRate / lag) / ++pitched;
  }, 120);
  return () => { clearInterval(timer); context.close(); };
}

function vision(video, counts, elapsed, status) {
  const worker = new Worker('/static/vision-worker.js');
  let busy = true;
  let closed = false;
  let nose = null;
  let brow = false;
  let shoulders = null;
  status(tr('studio.quality_wait'));
  const failed = () => {
    busy = true;
    status(tr('common.unavailable'));
  };
  worker.onerror = failed;
  worker.onmessage = ({ data: result }) => {
    if (result.error) return failed();
    busy = false;
    if (result.ready) return;
    counts.frames = (counts.frames || 0) + 1;
    if (result.one) {
      counts.face = (counts.face || 0) + 1;
      if (nose !== null && Math.abs(nose - result.nose) > 0.045) counts.motion = (counts.motion || 0) + 1;
      if (shoulders !== null && result.shoulders !== null && Math.abs(shoulders - result.shoulders) > 0.045) counts.body = (counts.body || 0) + 1;
      if (result.hand) {
        counts.hands = (counts.hands || 0) + 1;
        const at = Math.round(elapsed()*1000);
        if(!counts.handMarks?.length || at-counts.handMarks.at(-1)>3000) counts.handMarks=[...(counts.handMarks||[]),at].slice(-50);
        counts.handTime ??= Math.round(elapsed());
      }
      if (result.brow && !brow) counts.brows = (counts.brows || 0) + 1;
      counts.faceTime ??= Math.round(elapsed());
    }
    brow = result.brow;
    nose = result.nose;
    shoulders = result.shoulders;
    status(result.one ? tr('studio.quality_face', { n: counts.frames }) : tr('studio.quality_bad'));
  };
  worker.postMessage({ init: true });
  const timer = setInterval(async () => {
    if (busy || video.readyState < 2 || !video.srcObject?.getVideoTracks()[0]?.enabled) return;
    busy = true;
    try {
      const frame = await createImageBitmap(video, {
        resizeWidth: 420,
        resizeHeight: Math.round((video.videoHeight / video.videoWidth) * 420)
      });
      if (closed) return frame.close();
      worker.postMessage({ frame, time: Math.floor(performance.now()) }, [frame]);
    } catch {
      busy = false;
    }
  }, 280);
  return () => { closed = true; clearInterval(timer); worker.terminate(); };
}

async function connect(meeting, stream, onStatus, register) {
  const config = await api('signal', { id: meeting.id, join: true });
  const peer = new RTCPeerConnection(config);
  const remote = $('#remote');
  let since = 0;
  let closed = false;
  let busy = false;
  const candidates = [];
  const send = (signal) => api('signal', { id: meeting.id, signal });
  register(() => { closed = true; peer.close(); });
  stream.getTracks().forEach((track) => peer.addTrack(track, stream));
  peer.ontrack = ({ streams }) => { if (remote) remote.srcObject = streams[0]; };
  peer.onicecandidate = (event) => {
    if (event.candidate) send({ ice: event.candidate }).catch(() => onStatus(tr('studio.status_lost')));
  };
  peer.onconnectionstatechange = () => {
    if (closed) return;
    onStatus(peer.connectionState === 'connected' ? tr('studio.status_connected') : peer.connectionState === 'failed' ? tr('studio.status_lost') : tr('studio.status_connecting'));
  };
  const hello = Date.now();
  const poll = async () => {
    if (busy || closed) return;
    busy = true;
    try {
      const { messages } = await api('signal', { id: meeting.id, since });
      for (const { id, body } of messages) {
        since = id;
        if (body.hello && meeting.hosting && !closed) {
          if (peer.signalingState !== 'stable') continue;
          await peer.setLocalDescription(await peer.createOffer());
          await send({ sdp: peer.localDescription, reply: body.hello });
        } else if (body.sdp) {
          if (body.reply && body.reply !== hello) continue;
          if (body.sdp.type === 'answer' && peer.signalingState !== 'have-local-offer') continue;
          await peer.setRemoteDescription(body.sdp);
          if (body.sdp.type === 'offer') {
            await peer.setLocalDescription(await peer.createAnswer());
            await send({ sdp: peer.localDescription });
          }
          for (const candidate of candidates) await peer.addIceCandidate(candidate).catch(() => {});
          candidates.length = 0;
        } else if (body.ice) {
          if (peer.remoteDescription) await peer.addIceCandidate(body.ice).catch(() => {});
          else candidates.push(body.ice);
        } else if (body.analysis != null) {
          const node = $('#remoteStatus');
          if (node) node.textContent = body.analysis ? tr('studio.analysis_shared') : tr('studio.analysis_off');
        }
      }
    } catch (error) {
      if (!closed) {
        onStatus(error.message);
        peer.close();
        closed = true;
      }
    } finally {
      busy = false;
    }
  };
  await api('signal', { id: meeting.id, since: 0 });
  if (!meeting.hosting) await send({ hello });
  const timer = setInterval(poll, 1200);
  register(() => clearInterval(timer));
  return send;
}

export function studio(app, state, meeting, mode, saveReport) {
  stopStudio();
  let stream;
  let started = null;
  let closed = false;
  let seconds = 0;
  let counts = null;
  let recognizer = null;
  let listening = false;
  let speaking = false;
  let turn = 0;
  let finalText = '';
  let stopAudio;
  let stopVideo;
  let send;
  let previewing = false;
  let replyTimer;
  let hintTimer;
  let lastHint = 0;
  let hintNode = null;
  let lastFinalStart = 0;
  let lastFinalEnd = 0;
  let interimText = '';
  let cloud = false;
  const segments = [];
  const disposers = [];
  const key = uid();
  const register = (fn) => (closed ? fn() : disposers.push(fn));
  const status = (text) => { const node = $('#status'); if (!closed && node) node.textContent = text; };
  const elapsed = () => (started ? (performance.now() - started) / 1000 : 0);
  const canRecognize = window.SpeechRecognition || window.webkitSpeechRecognition;
  const practiceLang = state.profile.practice_language || 'en';
  const recognitionLang = langTag[practiceLang] || 'en-US';
  const pad = (v) => String(v).padStart(2,'0');
  let person;
  let pending = false;
  let requestNo = 0;
  let currentLine = '';
  let promptStart = 0;
  let turnStart = 0;
  let lastHintType = '';
  let noMedia = false;
  const history = [];
  const asked = [];
  const entryMode = Object.keys(formats).find(k => formats[k].includes(mode)) || (modes.includes(mode) ? mode : 'pitch');
  const setup = meeting ? `<h3>${esc(meeting.topic || tr('studio.meeting_topic'))}</h3>` : `
    <div class="spread"><h3>${tr('practice.title')}</h3><span class="pill">${esc(state.languages.find(x=>x.id===practiceLang)?.name)}</span></div>
    <label>${tr('studio.mode')}<select id="mode">${modes.map(k=>`<option value="${k}" ${k===entryMode?'selected':''}>${tr('mode.'+k)}</option>`).join('')}</select></label>
    <label>${tr('talk.scenario')}<select id="scenario"></select></label>
    <label>${tr('studio.focus')}<select id="focus">${['structure','negotiation','delivery','presence'].map(k=>`<option value="${k}" ${k===state.profile.focus?'selected':''}>${tr('studio.focus_'+k)}</option>`).join('')}</select></label>
    <label>${tr('studio.goal')}<input id="goal" maxlength="200" value="${esc(state.profile.goal)}"></label>`;
  app.innerHTML = `<div class="title"><button class="secondary" data-go="${meeting?'people':'practice'}" aria-label="${tr('common.back')}">${i('ChevronLeft')}</button>
    <h1>${meeting?tr('studio.meeting_topic')+' #'+meeting.id:tr('talk.title')}</h1></div>
    <div class="layout talk-layout"><div class="stack">
    <section class="panel talk-room">
      ${!meeting?`<div class="talk-stage"><div id="studio-assistant" class="assistant-mini"></div>
        <div class="dialogue-copy"><div class="eyebrow" id="speaker-name"></div><p id="prompt" aria-live="polite"></p>
        <button class="link" id="replay">${i('Play',16)} ${tr('talk.listen')}</button>
        <button class="secondary" id="interrupt" hidden>${tr('studio.interrupt')}</button>
        <small id="voice-note"></small></div></div>`:''}
      <div class="camera ${meeting?'live':''}" ${meeting?'':'hidden'}>${meeting?'<video id="remote" autoplay playsinline></video>':''}<video id="local" autoplay muted playsinline></video></div>
      <div class="talk-controls">
        <div class="spread"><b id="status" role="status">${tr('studio.status_off')}</b><span id="timer">00:00</span></div>
        <small id="quality"></small><small id="remoteStatus"></small>
        ${canRecognize?`<label class="check"><input type="checkbox" id="speech">${tr('talk.recognize')}</label>`:`<p class="small">${tr('studio.no_speech')}</p>`}
        <div id="live-hint" hidden></div>
        <div id="during" hidden>${meeting?'':`<textarea id="answer-line" rows="2" maxlength="1500" placeholder="${tr('talk.write')}" aria-label="${tr('talk.write')}"></textarea>
          <div class="actions"><button class="primary" id="next">${tr('studio.next')}${i('ArrowRight',16)}</button>
          <button class="link" id="guidance">${i('Lightbulb',16)} ${tr('practice.coach')}</button></div>
          <small id="usage"></small>`}</div>
        <div class="actions">
          <button class="primary" id="preview">${i('Camera')} ${tr('studio.preview')}</button>
          ${meeting?'':`<button class="secondary" id="audio-only">${i('Mic')} ${tr('talk.audio')}</button><button class="link" id="keyboard">${tr('talk.keyboard')}</button>`}
          <button class="primary" id="start" hidden>${meeting?tr('studio.join'):tr('studio.start')}</button>
          <button class="secondary" id="mute" hidden>${i('Mic')} ${tr('studio.mute')}</button>
          <button class="secondary" id="cam" hidden>${i('Camera')} ${tr('studio.camera_off')}</button>
          <button class="danger" id="end" hidden>${i('PhoneOff')} ${tr('studio.end')}</button></div>
      </div>
    </section>
    <section class="panel box transcript-live"><div class="spread"><h3>${tr('studio.transcript_live')}</h3><span class="pill" id="speech-state">${tr('talk.off')}</span></div>
      <div id="live-transcript" class="live-transcript" aria-live="polite"><p class="muted small">${tr('studio.transcript_note')}</p></div><p class="small" id="interim"></p></section>
    </div>
    <aside class="stack"><section class="panel box talk-options">${setup}
      <label class="check"><input type="checkbox" id="analysis">${tr('studio.consent_analysis')}</label>
      <label class="check" ${state.demo?'hidden':''}><input type="checkbox" id="once">${tr('talk.transient')}</label>
      <label class="check"><input type="checkbox" id="save-text">${tr('studio.consent_transcript')}</label>
      ${!meeting?`<label class="check"><input type="checkbox" id="auto-turn" checked>${tr('talk.auto')}</label>
      <label class="check"><input type="checkbox" id="tips" checked>${tr('talk.tips')}</label>
      <label class="check"><input type="checkbox" id="sound" ${state.profile.sound?'checked':''}>${tr('assistant.sound')}</label>`:''}
      ${state.ai&&!meeting?`<label class="check"><input type="checkbox" id="cloud">${tr('talk.cloud')}</label>`:''}
      <label class="check" ${state.demo?'hidden':''}><input type="checkbox" id="pulse">${tr('studio.pulse')}</label><input id="csv" hidden type="file" accept=".csv"><small id="hint" hidden>${tr('studio.csv_hint')}</small>
      <p class="small">${tr('studio.consent_note')} ${tr('studio.transcript_ttl',{n:state.features.transcript_ttl_days})}</p>
      ${meeting?'':`<span class="pill" id="route">${tr('studio.local_route')}</span>`}</section>
      ${meeting?'':`<section class="panel box"><h3>${tr('practice.facts')}</h3><ul id="facts"></ul></section>`}</aside></div>`;

  if (!meeting) {
    const pick = () => {
      person = state.speakers[$('#scenario').value];
      const item = state.scenarios.find(x=>x.id===$('#scenario').value);
      silence();
      $('#speaker-name').textContent = person.buyer;
      $('#prompt').textContent = person.opening;
      $('#facts').innerHTML = item.facts.map(x=>`<li>${esc(x)}</li>`).join('');
      $('#goal').placeholder = item.goal;
    };
    const refresh = () => {
      const ids = formats[$('#mode').value];
      $('#scenario').innerHTML = state.scenarios.filter(s=>ids.includes(s.id)).map(s=>`<option value="${s.id}" ${s.id===mode?'selected':''}>${esc(s.title)}</option>`).join('');
      pick();
    };
    $('#mode').onchange = refresh;
    $('#scenario').onchange = pick;
    refresh();
  }
  const assistant = document.getElementById('studio-assistant');
  if (assistant) {
    mountAssistant(assistant, {
      motion: state.profile.motion === 'reduced' || window.matchMedia?.('(prefers-reduced-motion: reduce)').matches ? 'reduced' : 'full',
      sound: state.profile.sound,
      lang: state.profile.language,
      name: tr('assistant.name'),
      pauseLabel: tr('assistant.pause'),
      fallbackLabel: tr('assistant.fallback'),
      text: tr('assistant.listen')
    });
    assistantState('listen', tr('assistant.listen'));
  }
  const clearHint = () => { hintNode?.remove(); hintNode = null; };
  const showHint = (text) => {
    if (closed || !text || Date.now() - lastHint < 18000) return;
    lastHint = Date.now();
    clearHint();
    const node = document.createElement('div');
    node.className = 'live-hint';
    node.innerHTML = `<span>${i('Lightbulb', 16)} ${esc(text)}</span><button class="link">${tr('studio.hint_dismiss')}</button>`;
    node.querySelector('button').onclick = clearHint;
    $('#live-hint').after(node);
    hintNode = node;
    setTimeout(clearHint, 14000);
  };

  function stopListening() {
    clearTimeout(replyTimer);
    listening = false;
    if (!closed) $('#speech-state').textContent = tr('talk.off');
    const previous = recognizer;
    recognizer = null;
    previous?.abort();
  }

  cleanup = () => {
    closed = true;
    stopAssistant();
    stopListening();
    clearInterval(hintTimer);
    clearHint();
    silence();
    stopAudio?.();
    stopVideo?.();
    stream?.getTracks().forEach((track) => track.stop());
    disposers.forEach((fn) => fn());
  };

  $('#save-text').checked = !!state.demo;
  $('#save-text').onchange = () => {
    $('#once').disabled = $('#save-text').checked;
    if ($('#once').disabled) $('#once').checked=false;
  };
  $('#once').onchange = () => { $('#save-text').disabled=$('#once').checked; };
  $('#pulse').onchange = (event) => {
    $('#csv').hidden = $('#hint').hidden = !event.target.checked;
  };
  async function preview(video) {
    if (previewing || started || closed) return;
    previewing = true;
    try {
      if (meeting) await api('signal', { id:meeting.id, since:0 });
      if (closed) return;
      stream = await navigator.mediaDevices.getUserMedia({
        video:video?{width:{ideal:720},facingMode:'user'}:false,
        audio:{echoCancellation:true, noiseSuppression:true}
      });
      if (closed) return stream.getTracks().forEach(track=>track.stop());
      if (video) {
        $('.camera').hidden=false;
        $('#local').srcObject=stream;
        stream.getVideoTracks()[0].onended=()=>status(tr('studio.camera_needed'));
      }
      ready();
    } catch {status(tr('talk.device'));}
    finally {previewing=false;}
  }
  function ready() {
    silence();
    for(const id of ['#preview','#audio-only','#keyboard'])if($(id))$(id).hidden=true;
    $('#start').hidden=false;
    status(tr('studio.status_ready'));
  }
  $('#preview').onclick = () => preview(true);
  if(!meeting){
    $('#audio-only').onclick = () => preview(false);
    $('#keyboard').onclick = () => {
      if(previewing)return;
      noMedia=true;
      for(const id of ['#analysis','#speech'])if($(id)){$(id).checked=false;$(id).disabled=true;}
      ready();
      $('#start').click();
    };
  }
  function append(role,text,start,end) {
    const segment = { role, text, start_ms:start, end_ms:end };
    segments.push(segment);
    const row = document.createElement('p');
    row.className = 'segment-live ' + role;
    const stamp = start == null ? '' : pad(Math.floor(start/60000))+':'+pad(Math.floor(start/1000)%60);
    row.innerHTML = `<span>${stamp}</span><b>${esc(role==='buyer'?person.buyer:tr('studio.role_'+role))}</b> ${esc(text)}`;
    const node = $('#live-transcript');
    node.append(row);
    node.scrollTop = node.scrollHeight;
    return segment;
  }

  const ms = () => Math.round(elapsed()*1000);
  function say(text, role = 'buyer', repeat = false) {
    if (closed || meeting) return;
    silence();
    clearTimeout(replyTimer);
    $('#prompt').textContent = text;
    $('#prompt').dataset.role = role;
    $('#speaker-name').textContent = role==='buyer'?person.buyer:tr('assistant.name');
    $('#voice-note').textContent = '';
    promptStart = ms();
    let spoken;
    if (started && !repeat) {
      if (role==='buyer') {
        history.push({ role, text });
        asked.push(text);
      }
      spoken = append(role,text,promptStart,promptStart);
    }
    const finish = reason => {
      speaking = false;
      if (closed) return;
      turnStart = ms();
      if (spoken) spoken.end_ms = turnStart;
      $('#interrupt').hidden = true;
      $('#replay').hidden = false;
      if (reason==='unavailable') $('#voice-note').textContent = tr('talk.unavailable');
      if (started) status(tr('studio.status_your_turn'));
      assistantState(started?'listen':'idle',tr(started?'assistant.listen':'assistant.idle'));
    };
    if (!$('#sound').checked && !repeat) return finish('muted');
    speaking = true;
    $('#interrupt').hidden = false;
    $('#replay').hidden = true;
    speak(text,role==='buyer'?practiceLang:state.profile.language,{
      start:()=>status(tr('talk.speaking')),done:finish
    });
  }

  const lastWords = () => segments.filter(x=>x.role==='learner' && x.start_ms!=null && x.end_ms>=ms()-25000);
  const noise = /^(?:(?:hi|hey|hello|yo|hi there|hello there|test|testing|check|okay|ok|thanks|thank you|bye|goodbye|привет|здравствуй(те)?|тест|проверка|спасибо|пока|hola|gracias|adios|你好|谢谢|再见)[\s.!?,…]*)+$/iu;
  const meaningful = (text) => {
    const clean = String(text || '').trim();
    if (clean.replace(/[^\p{L}\p{N}]/gu, '').length < 3) return false;
    return !noise.test(clean);
  };
  function coachTip() {
    const recent = lastWords();
    const line = recent.map(x=>x.text).join(' ');
    const focus = $('#focus').value;
    const clearView = counts?.frames>=6 && !counts.cameraOff && counts.face/counts.frames>.7;
    if (clearView && (focus==='presence'||/versus|instead|сравн|вариант|первый|второй|两|对比|frente|opciones|нұсқа/iu.test(line))) return 'talk.gesture';
    if (counts?.frames>=6 && !counts.cameraOff && counts.face/counts.frames<.55) return 'talk.frame';
    if (focus==='negotiation' && line && !/[?？]/.test(line)) return 'talk.probe';
    if (/(?:^|[^\p{L}])(?:um+|uh+|you know|basically|эм+|ну+|типа|este|pues|яғни)(?=$|[^\p{L}])|那个|嗯/iu.test(line)) return 'exercise.filler';
    if (counts?.wpm>170 && practiceLang!=='zh') return 'exercise.pace';
    if (counts?.voice && elapsed()>20 && !counts.pauses) return 'exercise.pause';
    if (focus==='structure' && line.length>100) return 'talk.point';
    return '';
  }

  if (!meeting) {
    $('#interrupt').onclick = silence;
    $('#replay').onclick = () => say($('#prompt').textContent,$('#prompt').dataset.role||'buyer',true);
    $('#sound').onchange = () => {if(!$('#sound').checked) silence();};
    $('#tips').onchange = clearHint;
    $('#guidance').onclick = () => {
      if(pending)return;
      const hint = coachTip() || (currentLine?'talk.point':'talk.probe');
      say(tr(hint),'coach');
    };
    $('#answer-line').oninput = () => clearTimeout(replyTimer);
    $('#auto-turn').onchange = () => clearTimeout(replyTimer);
    $('#next').onclick = async () => {
      if (closed || pending) return;
      if(turn>=11) {status(tr('studio.status_done'));return;}
      const field = $('#answer-line');
      const typed = field.value.trim();
      const line = [currentLine,typed].join(' ').trim();
      if (!line) { status(tr('talk.need'));field.focus();return; }
      if (!meaningful(line)) { status(tr('talk.short'));field.focus();return; }
      silence();
      clearTimeout(replyTimer);
      if(typed)append('learner',typed,null,null);
      field.value = '';
      currentLine = '';
      const previous = history.slice(-12);
      history.push({role:'learner',text:line});
      turn++;
      let question = localQuestion(person,line,asked,state.closing);
      const token = ++requestNo;
      if(cloud) {
        pending = true;
        $('#next').disabled = true;
        $('#guidance').disabled = true;
        $('#replay').disabled = true;
        assistantState('think',tr('assistant.think'));
        status(tr('assistant.think'));
        try {
          const r = await api('voice',{consent:true,session:key,key:uid(),text:line.slice(-1500),scenario:$('#scenario').value,history:previous});
          if (closed || token!==requestNo) return;
          question = r.question;
          $('#usage').textContent = r.metrics.model+' · '+r.metrics.latencyMs+' ms';
          $('#route').textContent = tr('studio.cloud_route');
        } catch (error) {
          if (closed || token!==requestNo) return;
          $('#route').textContent = tr('studio.local_route');
          toast(error.message);
        } finally {
          if (!closed && token===requestNo) {
            pending = false;
            $('#next').disabled = false;
            $('#guidance').disabled = false;
            $('#replay').disabled = false;
          }
        }
      }
      if (!question) {
        $('#next').disabled=true;
        status(tr('studio.status_done'));
        assistantState('celebrate',tr('assistant.celebrate'));
        return;
      }
      say(question);
    };
  }
  function analysis() {
    if (!$('#analysis')?.checked) return;
    counts = { pauses: 0, face: 0, frames: 0, hands: 0, brows: 0, motion: 0, voice: 0 };
    stopAudio = audioMetrics(stream, counts, elapsed, () => speaking || pending);
    if (stream.getVideoTracks()[0]?.enabled) stopVideo = vision($('#local'), counts, elapsed, (text) => {
      const node = $('#quality');
      if (node) node.textContent = text;
    });
    send?.({ analysis: true }).catch(() => {});
  }

  if ($('#analysis')) $('#analysis').onchange = () => {
    if (!started) return;
    if ($('#analysis').checked) analysis();
    else {
      stopAudio?.(); stopVideo?.(); counts = null;
      const node = $('#quality');
      if (node) node.textContent = tr('studio.analysis_off');
      send?.({ analysis: false }).catch(() => {});
    }
  };

  function recognize() {
    if (closed || listening || !$('#speech')?.checked || !canRecognize || !stream.getAudioTracks()[0]?.enabled) return;
    const current = new canRecognize();
    listening = true;
    $('#speech-state').textContent=tr('common.available');
    current.onspeechstart = () => {
      if (current===recognizer && !speaking) {clearTimeout(replyTimer); lastFinalStart=ms();}
    };
    recognizer = current;
    current.lang = recognitionLang;
    current.continuous = true;
    current.interimResults = true;
    current.onresult = (event) => {
      if (current !== recognizer || !listening || closed || speaking || pending || !stream.getAudioTracks()[0].enabled) return;
      interimText = '';
      for (let index = event.resultIndex; index < event.results.length; index += 1) {
        const result = event.results[index];
        const text = result[0].transcript.trim();
        if (!result.isFinal) {
          interimText += text + ' ';
          continue;
        }
        if (!meaningful(text)) continue;
        finalText += ' ' + text;
        currentLine = (currentLine+' '+text).trim();
        const nowMs = ms();
        const start = Math.min(nowMs, Math.max(lastFinalEnd, turnStart, lastFinalStart));
        append('learner',text,start,nowMs);
        lastFinalEnd=nowMs;
        lastFinalStart=0;
        if(counts && practiceLang!=='zh') {
          const recent=lastWords();
          const span=nowMs-recent[0].start_ms;
          if(span>=6000)counts.wpm=Math.round(recent.map(x=>x.text).join(' ').trim().split(/\s+/u).length*60000/span);
        }
      }
      const interim = $('#interim');
      if (interim) interim.textContent = interimText ? tr('studio.interim') + ' ' + interimText : '';
      clearTimeout(replyTimer);
      if (!meeting && turn<11 && !interimText && currentLine && $('#auto-turn').checked) {
        replyTimer = setTimeout(() => {
          if(current===recognizer && !closed && listening && !speaking && !pending &&
             $('#auto-turn').checked && !$('#answer-line').value.trim()) $('#next').click();
        }, $('#mode').value==='presentation'?5500:2700);
      }
    };
    const failed = () => {
      if (current === recognizer) {
        stopListening();
        status(tr('studio.no_speech'));
      }
    };
    current.onerror = (event) => { if (event.error !== 'no-speech') failed(); };
    const restart = () => { if (current === recognizer && listening && !closed) try { current.start(); } catch { failed(); } };
    current.onend = restart;
    restart();
  }

  if ($('#speech')) $('#speech').onchange = () => {
    if (!started) return;
    if ($('#speech').checked) recognize();
    else { stopListening(); interimText = ''; }
  };

  $('#start').onclick = async () => {
    if (closed||started) return;
    $('#start').disabled=true;
    if (meeting) {
      try { status(tr('studio.status_connecting')); send = await connect(meeting, stream, status, register); }
      catch (error) { status(error.message); $('#start').disabled = false; return; }
    }
    if (closed) return;
    silence();
    started = performance.now();
    $('#start').hidden=true;
    $('#end').hidden=false;
    $('#mute').hidden=noMedia;
    $('#cam').hidden=!stream?.getVideoTracks().length;
    analysis();
    recognize();
    if (!meeting) {
      for (const id of ['#scenario','#mode','#cloud']) if($(id))$(id).disabled=true;
      $('#during').hidden=false;
      cloud = !!$('#cloud')?.checked;
      if (cloud) $('#route').textContent = tr('studio.cloud_route');
      say(person.opening);
      if (noMedia) $('#answer-line').focus({preventScroll:true});
    }
    hintTimer = setInterval(() => {
      if (closed || pending || speaking || !counts || meeting || !$('#tips').checked) return;
      const tip = coachTip();
      if (tip && tip!==lastHintType && Date.now()-lastHint>18000) {
        const last = lastWords().at(-1);
        const stamp = last ? pad(Math.floor(last.end_ms/60000))+':'+pad(Math.floor(last.end_ms/1000)%60)+' · ' : '';
        showHint(stamp + tr(tip));
        if(tip==='talk.gesture') assistantState('gesture',tr(tip));
        lastHintType = tip;
      }
    }, 3000);
  };

  $('#mute').onclick = () => {
    const track = stream.getAudioTracks()[0];
    track.enabled = !track.enabled;
    $('#mute').textContent = track.enabled ? tr('studio.mute') : tr('studio.unmute');
    if (!track.enabled) stopListening();
    else recognize();
  };
  $('#cam').onclick = () => {
    const track = stream.getVideoTracks()[0];
    track.enabled = !track.enabled;
    if (counts) counts.cameraOff = track.enabled ? 0 : 1;
    if (!track.enabled) { stopVideo?.(); stopVideo = null; }
    else if (counts && $('#analysis')?.checked) { stopVideo = vision($('#local'), counts, elapsed, (text) => { const node = $('#quality'); if (node) node.textContent = text; }); }
    $('#cam').textContent = track.enabled ? tr('studio.camera_off') : tr('studio.camera_on');
    status(track.enabled ? tr('studio.status_recording') : tr('studio.camera_off'));
  };
  $('#end').onclick = async () => {
    if(closed) return;
    if (elapsed()<600 && !confirm(tr('studio.end_confirm'))) return;
    if (!meeting && $('#answer-line').value.trim()) append('learner',$('#answer-line').value.trim(),null,null);
    silence();
    seconds = Math.min(meeting?3600:600, Math.max(1, Math.ceil(elapsed())));
    stopStudio();
    const transcriptConsent = $('#save-text').checked;
    const safeCounts = counts ? { ...counts } : {};
    if (finalText.trim()) {
      safeCounts.words = finalText.trim().split(/\s+/).length;
      safeCounts.wpm = Math.round(safeCounts.words * 60 / seconds);
      if (practiceLang === 'zh') {delete safeCounts.words; delete safeCounts.wpm;}
        }
    let pulse;
    const file = $('#pulse')?.checked && $('#csv').files[0];
    if (file && file.size < 200000) {
      const readings = (await file.text()).trim().split(/\r?\n/).map((line) => line.split(',').map(Number)).filter(([time, value]) => time >= 0 && time <= seconds && value > 0 && value < 300);
      if (readings.length >= 2 && readings.at(-1)[0] - readings[0][0] >= seconds * 0.7) {
        const bpm = readings.reduce((sum, row) => sum + row[1], 0) / readings.length;
        pulse = { bpm: Math.round(bpm * 10) / 10, coverage: Math.min(1, (readings.at(-1)[0] - readings[0][0]) / seconds) };
      } else {
        toast(tr('studio.pulse_note'));
      }
    }
    const report = {
      mode_key: meeting ? 'live' : $('#mode').value,
      seconds,
      goal: meeting ? meeting.topic : $('#goal')?.value,
      focus: meeting ? state.profile.focus : $('#focus')?.value,
      scenario: meeting ? '' : $('#scenario').value,
      text_input: noMedia,
      counts: safeCounts,
      segments,
      consent: {
        analysis: !!$('#analysis')?.checked,
        transcript: transcriptConsent,
        cloud: !!$('#cloud')?.checked
      }
    };
    if (pulse) report.pulse = pulse;
    try {
      await saveReport(report, key);
    } catch (error) {
      toast(error.message);
      location.hash = meeting ? 'people' : 'practice';
    }
  };

  const timer = setInterval(() => {
    seconds = Math.floor(elapsed());
    const node = $('#timer');
    if (node) node.textContent = [Math.floor(seconds / 60), seconds % 60].map((value) => String(value).padStart(2, '0')).join(':');
    if (seconds >= (meeting?3600:600)) $('#end')?.click();
  }, 500);
  register(() => clearInterval(timer));
}
