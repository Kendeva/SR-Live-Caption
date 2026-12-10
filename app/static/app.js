'use strict';   // UI logic and UI strings in one file: [Indonesian (default), English]. Audio capture lives in audio-worklet.js.
const S = {
  latency: ['Latensi', 'Latency'], elapsed: ['Durasi', 'Elapsed'], signal: ['Suara', 'Signal'], jump: ['↓ Ke terbaru', '↓ Jump to latest'], theme: ['Ganti tema', 'Switch theme'],
  transcript: ['Transkrip langsung', 'Live transcript'], ui_lang: ['Bahasa antarmuka', 'Interface language'], mode: ['Mode', 'Mode'], mode_mic: ['Tatap muka', 'In person'],
  mode_tab: ['Online / Zoom', 'Online / Zoom'], speech_lang: ['Bahasa ucapan', 'Speech language'], lang_auto: ['Auto', 'Auto'], lang_id: ['Indonesia', 'Indonesian'], lang_en: ['English', 'English'],
  start: ['● Mulai', '● Start'], stop: ['■ Berhenti', '■ Stop'], close: ['Tutup', 'Dismiss'], text_size: ['Ukuran teks', 'Text size'], download: ['Unduh', 'Download'],
  font_minus: ['Perkecil huruf', 'Smaller text'], font_plus: ['Perbesar huruf', 'Larger text'], search: ['Cari di transkrip…', 'Search the transcript…'],
  review: ['Mode review', 'Review mode'], back_live: ['Kembali ke live', 'Back to live'], with_ts: ['dengan timestamp (txt, docx)', 'with timestamps (txt, docx)'],
  ph_title: ['Siap mencatat', 'Ready to caption'], listening_title: ['Mendengarkan…', 'Listening…'], fail: ['Gagal: ', 'Failed: '],
  listening_hint: ['Teks abu-abu miring masih bisa berubah; teks biasa sudah final.', 'Grey italic text can still change; normal text is final.'],
  step_mic1: ['Letakkan laptop sedekat mungkin dengan dosen.', 'Place the laptop as close as you can to the lecturer.'], step_mic3: ['Teks muncul beberapa detik setelah ucapan.', 'Text appears a few seconds after speech.'],
  step_mic2: ['Tekan Mulai, lalu izinkan akses mikrofon.', 'Press Start, then allow microphone access.'], step_tab2: ['Tekan Mulai, pilih Chrome Tab, lalu tab Zoom.', 'Press Start, choose Chrome Tab, then the Zoom tab.'],
  step_tab1: ['Buka Zoom lewat Zoom web client di tab Chrome/Edge (bukan aplikasi desktop).', 'Join Zoom through the Zoom web client in a Chrome/Edge tab (not the desktop app).'],
  step_tab3: ['Centang "Share tab audio", lalu klik Bagikan.', 'Tick "Share tab audio", then click Share.'],
  footer: ['Hanya Chrome/Edge. Semua pengenalan suara berjalan lokal di komputer ini.', 'Chrome/Edge only. All speech recognition runs locally on this computer.'],
  Idle: ['Idle', 'Idle'], Listening: ['Listening', 'Listening'], Processing: ['Processing', 'Processing'], Error: ['Error', 'Error'], Reconnecting: ['Menyambung ulang…', 'Reconnecting…'],
  n_lines: [(n) => `${n} baris`, (n) => `${n} lines`], done: [(n) => `Sesi selesai: ${n} kata. Unduh transkrip di bawah.`, (n) => `Session finished: ${n} words. Download the transcript below.`],
  no_sound: ['Tidak ada suara selama 10 detik. Dekatkan laptop ke sumber suara, atau pastikan Zoom bersuara dan "Share tab audio" dicentang.', 'No sound for 10 seconds. Move the laptop closer to the source, or make sure Zoom is playing and "Share tab audio" is ticked.'],
  unsupported: ['Browser tidak didukung. Gunakan Chrome atau Edge terbaru lewat http://localhost:8000.', 'Browser not supported. Use a recent Chrome or Edge via http://localhost:8000.'],
  no_device: ['Perangkat audio tidak ditemukan.', 'No audio device found.'], denied: ['Izin ditolak (mikrofon/berbagi tab). Izinkan akses lalu coba lagi.', 'Permission denied (microphone / tab sharing). Allow access and try again.'],
  no_audio: ['Tab yang dibagikan tidak punya audio. Ulangi: pilih "Chrome Tab", centang "Share tab audio", dan pakai Zoom web client.', 'The shared tab has no audio. Try again: choose "Chrome Tab", tick "Share tab audio", and use the Zoom web client.'],
  ended: ['Sumber audio berhenti (tab ditutup atau berbagi dihentikan).', 'The audio source stopped (tab closed or sharing ended).'], ws_lost: ['Koneksi ke server terputus. Mencoba menyambung ulang…', 'Lost connection to the server. Reconnecting…'], server_down: ['Server tidak terjangkau. Jalankan: python -m app.main', 'Server unreachable. Run: python -m app.main'],
  storage_full: ['Penyimpanan browser penuh: unduh transkrip sekarang.', 'Browser storage is full: download the transcript now.'], restored: ['Transkrip sesi sebelumnya dipulihkan. Menekan Mulai akan membuat sesi baru.', 'The previous session transcript was restored. Pressing Start begins a new session.'],
  new_session: ['Mulai sesi baru? Transkrip sebelumnya tetap ada di server (folder sessions/), tetapi tidak lagi dipulihkan di browser. Unduh dulu jika perlu.', 'Start a new session? The previous transcript stays on the server (sessions/ folder) but is no longer restored in the browser. Download it first if you need it.'],
};
const $ = (id) => document.getElementById(id);
const FRAME_S = 0.5, PARA_GAP_S = 1.2, PARA_MAX_WORDS = 60, SOUND_RMS = 0.003, SILENCE_S = 10;   // frame = 8000 samples @16 kHz; silence < ~-50 dBFS
let uiLang = localStorage.getItem('lck:ui') || ((navigator.language || '').startsWith('en') ? 'en' : 'id');
const t = (k, ...a) => { const v = S[k][uiLang === 'en' ? 1 : 0]; return typeof v === 'function' ? v(...a) : v; };
let words = [], segs = [], sid = null, ws = null, ctx = null, tracks = [], wake = null, cur = null;
let running = false, stopped = true, statusKey = 'Idle', frames = 0, lastSave = 0, lastSound = 0, lastEnd = 0, lastText = '', reconnectTimer, stopTimer, tickTimer;
function applyI18n() {
  document.documentElement.lang = uiLang; $('ui-lang').value = uiLang;
  for (const [a, prop] of [['i18n', 'textContent'], ['i18n-ph', 'placeholder'], ['i18n-title', 'title'], ['i18n-aria', 'ariaLabel']])
    document.querySelectorAll(`[data-${a}]`).forEach((e) => { e[prop] = t(e.getAttribute('data-' + a)); });
}
const val = (name) => document.querySelector(`input[name=${name}]:checked`).value;
const lock = (on) => document.querySelectorAll('input[name=mode], input[name=language]').forEach((r) => { r.disabled = on; });
function setStatus(key) {
  statusKey = key; $('status').textContent = t(key); $('status-chip').dataset.state = key.toLowerCase(); document.body.classList.toggle('running', running);
  document.title = (running ? '● ' : '') + 'Live Caption';   // the tab strip shows recording while another window is in front
}
function banner(id, msg, kind = '') { const e = $(id); e.querySelector('.msg').textContent = msg; e.dataset.kind = kind; e.hidden = !msg; }
const showError = (msg) => { banner('error', msg); if (msg) setStatus('Error'); }, showNotice = (msg, kind) => banner('notice', msg, kind);
const fmtTime = (s) => { const p = (n) => String(Math.floor(n)).padStart(2, '0'); return (s >= 3600 ? Math.floor(s / 3600) + ':' : '') + p(s % 3600 / 60) + ':' + p(s % 60); };
const bars = [...$('level').children];
function onAudio(buf) {                       // level bars (-60..-10 dBFS) show the source reaches the app; 10 s of silence raises a notice
  let s = 0; for (const x of new Int16Array(buf)) s += x * x;
  const rms = Math.sqrt(s / (buf.byteLength / 2)) / 32768, n = rms > 0 ? Math.round((20 * Math.log10(rms) + 60) / 10) : 0;
  bars.forEach((b, i) => b.classList.toggle('on', i < n));
  if (rms < SOUND_RMS) return;
  lastSound = Date.now(); if ($('notice').dataset.kind === 'silence') showNotice('');
}
const keepAwake = async (on) => { try { wake = on ? await navigator.wakeLock?.request('screen') : (await wake?.release(), null); } catch (e) { /* the screen may dim */ } };
document.addEventListener('visibilitychange', () => { if (running && !document.hidden) keepAwake(true); });   // the browser drops the lock while hidden
const partialEl = Object.assign(document.createElement('span'), { id: 'partial' });
partialEl.setAttribute('aria-hidden', 'true');   // the log is a live region: announce confirmed words only
const nearBottom = () => { const b = $('live'); return b.scrollHeight - b.scrollTop - b.clientHeight < 80; };
const toBottom = () => { $('live').scrollTop = $('live').scrollHeight; };
const updateJump = () => { $('jump').hidden = !$('review').hidden || nearBottom(); };
function newPara(start) {                     // one paragraph per phrase, its start time in the margin
  $('confirmed').insertAdjacentHTML('beforeend', '<p class="para"><time></time><span class="txt"></span></p>');   // static markup, no user text
  const el = $('confirmed').lastElementChild; el.firstChild.textContent = start == null ? '' : fmtTime(start); cur = { tm: el.firstChild, txt: el.lastChild, n: 0 };
}
function addWords(list) {                     // confirmed words are only appended, never re-rendered
  for (const w of list) {
    if (!cur || (cur.n && (w.start - lastEnd >= PARA_GAP_S || (cur.n >= PARA_MAX_WORDS && /[.?!]$/.test(lastText))))) newPara(w.start);
    else if (!cur.tm.textContent) cur.tm.textContent = fmtTime(w.start);
    cur.txt.append((cur.n++ ? ' ' : '') + w.text); lastEnd = w.end; lastText = w.text;
  }
}
function setWords(list) { words = list; cur = null; lastEnd = 0; lastText = ''; $('confirmed').textContent = ''; addWords(words); render('', true); }
function render(partial = '', stick = nearBottom()) {
  if (!cur && partial) newPara(null);
  partialEl.textContent = partial ? (cur.n ? ' ' : '') + partial : '';
  if (cur) cur.txt.append(partialEl); else partialEl.remove();
  $('placeholder').hidden = words.length > 0 || !!partial;
  if (stick) toBottom();
  updateJump();
  for (const id of ['dl-txt', 'dl-docx', 'dl-srt', 'review-toggle']) $(id).disabled = !words.length;
}
function tick() {
  $('elapsed').textContent = fmtTime(frames * FRAME_S);
  if (running && $('notice').dataset.kind !== 'silence' && Date.now() - lastSound > SILENCE_S * 1000) showNotice(t('no_sound'), 'silence');
}
function save(force) {                        // browser mirror of the server autosave
  if (!sid || (!force && Date.now() - lastSave < 3000)) return;
  lastSave = Date.now();
  try { localStorage.setItem('lck:words:' + sid, JSON.stringify(words)); localStorage.setItem('lck:last', sid); } catch (e) { showError(t('storage_full')); }
}
function restore() {
  const last = localStorage.getItem('lck:last');
  let w = []; try { w = JSON.parse(localStorage.getItem('lck:words:' + last) || '[]'); } catch (e) { /* corrupt entry */ }
  if (w.length) { sid = last; setWords(w); tick(); showNotice(t('restored')); }
}
window.addEventListener('beforeunload', (e) => { save(true); if (running) e.preventDefault(); });   // a reload must not end a lecture
async function getAudioStream(mode) {
  if (!navigator.mediaDevices || !window.AudioWorklet) throw new Error(t('unsupported'));
  if (mode === 'mic') return navigator.mediaDevices.getUserMedia({ audio: { echoCancellation: false, noiseSuppression: false, autoGainControl: true } });
  const s = await navigator.mediaDevices.getDisplayMedia({ video: true, audio: true }); s.getVideoTracks().forEach((x) => x.stop());
  if (!s.getAudioTracks().length) throw new Error(t('no_audio'));
  return new MediaStream(s.getAudioTracks());
}
async function start() {
  showError(''); showNotice('');
  if (words.length && !confirm(t('new_session'))) return;
  let stream;
  try { stream = await getAudioStream(val('mode')); }
  catch (e) { showError(e.name === 'NotAllowedError' ? t('denied') : e.name === 'NotFoundError' ? t('no_device') : e.message); return; }
  tracks = stream.getTracks();
  tracks.forEach((x) => x.addEventListener('ended', () => running && stop(t('ended'))));
  sid = 's' + Date.now().toString(36) + Math.random().toString(36).slice(2, 6);
  Object.keys(localStorage).filter((k) => k.startsWith('lck:words:')).forEach((k) => localStorage.removeItem(k));   // ~5 MB quota: the server keeps old sessions
  frames = 0; setWords([]); toggleReview(false); $('latency').textContent = '–';
  try {
    ctx = new AudioContext({ sampleRate: 16000 });
    await ctx.audioWorklet.addModule('audio-worklet.js');
    const node = new AudioWorkletNode(ctx, 'pcm-sender');
    ctx.createMediaStreamSource(stream).connect(node);
    node.port.onmessage = (e) => { frames++; onAudio(e.data); if (ws && ws.readyState === WebSocket.OPEN) ws.send(e.data); };
  } catch (e) { showError(t('fail') + e.message); cleanupAudio(); return; }
  running = true; stopped = false; lastSound = Date.now(); connect(); keepAwake(true); lock(true);
  $('start').disabled = true; $('stop').disabled = false; $('stop').focus();
  $('rec-dot').classList.add('on'); setStatus('Listening'); tick(); tickTimer = setInterval(tick, 1000);
}
function connect() {
  const q = new URLSearchParams({ sid, t0: (frames * FRAME_S).toFixed(1), language: val('language') });
  ws = new WebSocket(`${location.protocol === 'https:' ? 'wss' : 'ws'}://${location.host}/ws/transcribe?${q}`);
  ws.onmessage = (ev) => onMessage(JSON.parse(ev.data)); ws.onerror = () => showError(t('ws_lost'));
  ws.onclose = () => { if (running) { setStatus('Reconnecting'); reconnectTimer = setTimeout(connect, 1500); } };
}
function onMessage(m) {
  if (m.type === 'update') {
    const stick = nearBottom();               // measure before the new words change the height
    words.push(...m.confirmed); addWords(m.confirmed);
    if (m.latency != null) $('latency').textContent = m.latency.toFixed(1) + ' s';
    render(m.partial, stick); save(false);
  } else if (m.type === 'status') { if (running) setStatus(m.value === 'processing' ? 'Processing' : 'Listening'); }
  else if (m.type === 'ready' || m.type === 'error') showError(m.message || '');
  else if (m.type === 'done' && !running) finishStop();
}
function cleanupAudio() { tracks.forEach((x) => x.stop()); tracks = []; ctx?.close(); ctx = null; bars.forEach((b) => b.classList.remove('on')); }
function stop(reason) {
  if (!running) return;
  running = false; clearTimeout(reconnectTimer); cleanupAudio(); keepAwake(false); setStatus('Processing'); if (reason) showError(reason);
  if (ws && ws.readyState === WebSocket.OPEN) { ws.send('stop'); stopTimer = setTimeout(finishStop, 8000); }   // fallback if 'done' never arrives
  else finishStop();
}
function finishStop() {
  if (stopped) return;                        // 'done' and the timeout can both fire
  stopped = true; clearTimeout(stopTimer);    // a stale timer must not end the NEXT session
  clearInterval(tickTimer); tick(); ws?.close(); ws = null;
  $('rec-dot').classList.remove('on'); setStatus('Idle'); render(''); save(true); lock(false);
  $('start').disabled = false; if (document.activeElement === $('stop')) $('start').focus();   // keep keyboard focus on a live control
  $('stop').disabled = true;
  if (words.length) showNotice(t('done', words.length));
}
const post = (body) => ({ method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
async function toggleReview(on) {
  $('review').hidden = !on; $('live').hidden = on; $('review-toggle').dataset.i18n = on ? 'back_live' : 'review'; applyI18n(); updateJump();
  if (!on) return;
  try { segs = (await (await fetch('/api/segments', post({ words }))).json()).segments; } catch (e) { showError(t('fail') + e.message); return; }
  drawReview();
}
function drawReview() {
  const q = $('search').value.trim().toLowerCase(), hits = segs.filter((s) => s.text.toLowerCase().includes(q));
  $('review-list').replaceChildren(...hits.map((s) => {
    const li = document.createElement('li'), tm = document.createElement('time');
    tm.textContent = fmtTime(s.start); li.append(tm, s.text); return li;
  }));
  $('review-count').textContent = t('n_lines', hits.length);
}
async function download(fmt) {
  try {
    const r = await fetch('/api/export/' + fmt, post({ words, timestamps: $('ts').checked }));
    if (!r.ok) throw new Error('HTTP ' + r.status);
    const a = Object.assign(document.createElement('a'), { href: URL.createObjectURL(await r.blob()), download: 'transkrip.' + fmt });
    a.click(); URL.revokeObjectURL(a.href);
  } catch (e) { showError(t('fail') + e.message); }
}
let fs = Number(localStorage.getItem('lck:fs')) || 28;
function setFs(d) {
  fs = Math.min(64, Math.max(16, fs + d)); document.documentElement.style.setProperty('--fs', fs + 'px'); localStorage.setItem('lck:fs', fs); if (d) toBottom();
}
const clicks = {
  start, stop: () => stop(), jump: toBottom, 'review-toggle': () => toggleReview($('review').hidden), 'font-plus': () => setFs(4), 'font-minus': () => setFs(-4),
  'dl-txt': () => download('txt'), 'dl-docx': () => download('docx'), 'dl-srt': () => download('srt'),
  theme: () => { const d = document.documentElement; d.dataset.theme = d.dataset.theme === 'dark' ? 'light' : 'dark'; localStorage.setItem('lck:theme', d.dataset.theme); },
};
for (const [id, fn] of Object.entries(clicks)) $(id).onclick = fn;
document.querySelectorAll('.banner .x').forEach((b) => { b.onclick = () => { b.parentElement.hidden = true; }; });
$('search').oninput = drawReview;
$('live').addEventListener('scroll', updateJump);
$('ui-lang').onchange = () => { uiLang = $('ui-lang').value; localStorage.setItem('lck:ui', uiLang); applyI18n(); setStatus(statusKey); };
applyI18n(); setStatus('Idle'); setFs(0); restore();
fetch('/api/info').then((r) => r.json()).then((i) => {
  $('info').textContent = `Model: ${i.model} · Device: ${i.device} (${i.compute_type})` + (i.load_seconds != null ? ` · load ${i.load_seconds}s` : '');
  const r = document.querySelector(`input[name=language][value="${i.language}"]`); if (r) r.checked = true;
}).catch(() => showError(t('server_down')));
if (!navigator.mediaDevices || !window.AudioWorklet) showError(t('unsupported'));
