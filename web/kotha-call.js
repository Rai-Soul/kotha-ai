/*!
 * Kotha AI website call widget — talk to your Kotha AI bot from any website.
 * MIT licence. No dependencies, no build step.
 *
 *   <script src="https://YOUR-BOT-HOST/kotha-call.js" data-server="https://YOUR-BOT-HOST" defer></script>
 *
 * Options (data-* attributes on the script tag):
 *   data-server    Bot address (required), e.g. https://203-0-113-10.sslip.io
 *   data-label     Button label (default "AI CALL")
 *   data-title     Panel title (default the page's <title>)
 *   data-color     Accent colour (default #ff7a1a)
 *   data-navigate  How a page the bot opens is shown: "spa" (history.pushState + popstate, for
 *                  React/Vue/Svelte routers: the call keeps going) or "newtab" (default, safe on
 *                  any site: the call keeps going in this tab).
 *
 * JavaScript API:
 *   KothaCall.identify({ name, phone })  Tell the bot who is calling (e.g. your logged-in user),
 *                                        so leads from website calls come with a phone number.
 *   KothaCall.open() / KothaCall.hangUp()
 *   window.addEventListener('kotha:navigate', e => { e.preventDefault(); myRouter.push(e.detail.path) })
 *     Handle navigation yourself: e.detail = { page, path, title }.
 */
(function () {
  'use strict';
  if (window.KothaCall) return;

  var script = document.currentScript || document.querySelector('script[data-server][src*="kotha-call"]');
  var cfg = (script && script.dataset) || {};
  var SERVER = (cfg.server || '').replace(/\/+$/, '');
  var LABEL = cfg.label || 'AI CALL';
  var TITLE = cfg.title || document.title || 'AI assistant';
  var COLOR = cfg.color || '#ff7a1a';
  var NAV = cfg.navigate === 'spa' ? 'spa' : 'newtab';
  var who = {};

  if (!SERVER) {
    console.warn('[kotha] add data-server="https://your-bot-host" to the script tag');
    return;
  }

  // ---------- styles ----------
  var css =
    '.kc-fab{position:fixed;right:18px;bottom:18px;z-index:2147483000;width:64px;height:64px;border-radius:50%;border:1px solid ' + COLOR + ';' +
    'background:radial-gradient(circle at 35% 30%,#2a2f3a,#0b0d12);color:#fff;cursor:pointer;display:grid;place-items:center;box-shadow:0 8px 26px rgba(0,0,0,.45),0 0 18px ' + COLOR + '55;font:700 9px/1 system-ui,sans-serif;letter-spacing:.08em}' +
    '.kc-fab svg{width:24px;height:24px;margin-top:6px}.kc-fab span{margin-bottom:8px;color:' + COLOR + '}' +
    '.kc-fab.kc-live{border-color:#ff3b3b;box-shadow:0 8px 26px rgba(0,0,0,.45),0 0 20px rgba(255,40,40,.55)}.kc-fab.kc-live span{color:#ff4d4d}' +
    '.kc-dot{position:absolute;top:3px;right:3px;width:14px;height:14px;border-radius:50%;background:#ff2d2d;border:2px solid #0b0d12;animation:kcPulse 1.4s ease-out infinite}' +
    '.kc-dot.kc-wait{background:#fbbf24;animation-duration:.9s}' +
    '@keyframes kcPulse{0%{box-shadow:0 0 0 0 rgba(255,45,45,.7)}70%{box-shadow:0 0 0 10px rgba(255,45,45,0)}100%{box-shadow:0 0 0 0 rgba(255,45,45,0)}}' +
    '@media (prefers-reduced-motion:reduce){.kc-dot{animation:none}}' +
    '.kc-panel{position:fixed;right:18px;bottom:94px;z-index:2147483001;width:300px;max-width:calc(100vw - 24px);border-radius:18px;padding:16px;color:#e8ecf3;' +
    'background:rgba(13,16,22,.92);backdrop-filter:blur(12px);-webkit-backdrop-filter:blur(12px);border:1px solid rgba(255,255,255,.12);box-shadow:0 18px 50px rgba(0,0,0,.5);font:14px/1.45 system-ui,sans-serif}' +
    '.kc-panel[hidden]{display:none}.kc-head{display:flex;align-items:center;justify-content:space-between;gap:8px}' +
    '.kc-title{font-weight:800;color:' + COLOR + ';letter-spacing:.06em}.kc-sub{font-size:12px;color:#9aa4b2}' +
    '.kc-x{background:none;border:0;color:#9aa4b2;font-size:22px;cursor:pointer;line-height:1;padding:4px 8px}' +
    '.kc-status{margin:14px 0;display:flex;align-items:center;gap:8px;min-height:20px}.kc-led{width:9px;height:9px;border-radius:50%;background:#6b7280;flex:none}' +
    '.kc-led.kc-on{background:#34d399}.kc-led.kc-busy{background:#fbbf24}.kc-led.kc-err{background:#f87171}' +
    '.kc-btn{width:100%;border:0;border-radius:999px;padding:11px 14px;font-weight:700;cursor:pointer;font-size:14px}' +
    '.kc-start{background:' + COLOR + ';color:#111}.kc-end{background:#ef4444;color:#fff}.kc-btn:disabled{opacity:.6;cursor:default}' +
    '@media (max-width:480px){.kc-panel{right:12px;left:12px;width:auto;bottom:92px}.kc-fab{right:12px;bottom:12px}}';
  var style = document.createElement('style');
  style.textContent = css;
  document.head.appendChild(style);

  var MIC =
    '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
    '<rect x="9" y="2" width="6" height="12" rx="3"/><path d="M5 10a7 7 0 0 0 14 0M12 17v5"/></svg>';

  // ---------- markup ----------
  var fab = document.createElement('button');
  fab.type = 'button';
  fab.className = 'kc-fab';
  fab.innerHTML = MIC + '<span></span>';
  var fabLabel = fab.querySelector('span');

  var panel = document.createElement('div');
  panel.className = 'kc-panel';
  panel.hidden = true;
  panel.setAttribute('role', 'dialog');
  panel.setAttribute('aria-label', 'AI voice call');
  panel.innerHTML =
    '<div class="kc-head"><div><div class="kc-title"></div><div class="kc-sub"></div></div><button type="button" class="kc-x"></button></div>' +
    '<div class="kc-status" aria-live="polite"><span class="kc-led"></span><span class="kc-msg"></span></div>' +
    '<button type="button" class="kc-btn"></button>';
  panel.querySelector('.kc-title').textContent = LABEL;
  panel.querySelector('.kc-sub').textContent = TITLE;
  var xBtn = panel.querySelector('.kc-x');
  var led = panel.querySelector('.kc-led');
  var msgEl = panel.querySelector('.kc-msg');
  var actBtn = panel.querySelector('.kc-btn');

  document.body.appendChild(panel);
  document.body.appendChild(fab);

  // ---------- state ----------
  var pc = null, stream = null, audio = null, timer = null, started = 0;
  var state = 'idle'; // idle | connecting | live | error
  var attempt = 0; // goes up on every start and hang-up, so a call that was ended while connecting stays ended

  function fmt(s) {
    var m = Math.floor(s / 60), r = s % 60;
    return m + ':' + (r < 10 ? '0' : '') + r;
  }

  function render(text) {
    var busy = state === 'connecting' || state === 'live';
    fab.classList.toggle('kc-live', busy);
    var dot = fab.querySelector('.kc-dot');
    if (busy && !dot) {
      dot = document.createElement('i');
      dot.className = 'kc-dot';
      dot.setAttribute('aria-hidden', 'true');
      fab.appendChild(dot);
    } else if (!busy && dot) dot.remove();
    if (dot) dot.classList.toggle('kc-wait', state === 'connecting');
    fabLabel.textContent = state === 'live' ? 'ON CALL' : state === 'connecting' ? 'CALLING' : LABEL;
    fab.setAttribute('aria-label', busy ? 'On call with the AI assistant. Open the call panel' : 'Call our AI assistant (uses your microphone)');

    led.className = 'kc-led' + (state === 'live' ? ' kc-on' : state === 'connecting' ? ' kc-busy' : state === 'error' ? ' kc-err' : '');
    if (text != null) msgEl.textContent = text;
    xBtn.textContent = busy ? '–' : '×';
    xBtn.setAttribute('aria-label', busy ? 'Minimise (the call continues)' : 'Close');
    actBtn.className = 'kc-btn ' + (busy ? 'kc-end' : 'kc-start');
    actBtn.textContent = busy ? 'End call' : state === 'error' ? 'Try again' : 'Start call';
  }

  function openPanel() {
    panel.hidden = false;
  }

  function waitIce(conn) {
    if (conn.iceGatheringState === 'complete') return Promise.resolve();
    return new Promise(function (res) {
      var t = setTimeout(res, 2500);
      conn.addEventListener('icegatheringstatechange', function () {
        if (conn.iceGatheringState === 'complete') { clearTimeout(t); res(); }
      });
    });
  }

  function navigate(m) {
    var path = String(m.path || '');
    // Only paths on this site; never a full URL from the network.
    if (!/^\/(?!\/)/.test(path)) return;
    var ev = new CustomEvent('kotha:navigate', { cancelable: true, detail: { page: m.page, path: path, title: m.title || '' } });
    if (!window.dispatchEvent(ev)) { panel.hidden = true; return; }
    panel.hidden = true;
    if (NAV === 'spa') {
      if (location.pathname + location.search !== path) history.pushState({ kotha: true }, '', path);
      window.dispatchEvent(new PopStateEvent('popstate', { state: { kotha: true } }));
      window.scrollTo({ top: 0, behavior: 'smooth' });
    } else {
      var w = window.open(path, '_blank', 'noopener');
      if (!w) msgEl.textContent = 'Allow pop-ups to see the page: ' + path;
    }
  }

  function start() {
    if (pc || state === 'connecting') return;
    if (!navigator.mediaDevices || !window.RTCPeerConnection) {
      state = 'error';
      render('This browser cannot make calls. Try Chrome, Edge or Safari.');
      return;
    }
    var mine = ++attempt;
    function ended() { return mine !== attempt; }
    state = 'connecting';
    render('Connecting… allow the microphone');
    navigator.mediaDevices
      .getUserMedia({ audio: { echoCancellation: true, noiseSuppression: true, autoGainControl: true } })
      .then(function (s) {
        if (ended()) { s.getTracks().forEach(function (t) { t.stop(); }); return; }
        stream = s;
        pc = new RTCPeerConnection({ iceServers: [{ urls: 'stun:stun.l.google.com:19302' }] });
        s.getTracks().forEach(function (t) { pc.addTrack(t, s); });
        // Messages from the bot (pages to open). Created before the offer. No keep-alive pings:
        // the server would then expect one every 3 s, which background tabs can't promise.
        var dc = pc.createDataChannel('chat', { ordered: true });
        dc.onmessage = function (ev) {
          try {
            var m = JSON.parse(String(ev.data));
            if (m && m.type === 'kotha-navigate') navigate(m);
          } catch (e) { /* not JSON */ }
        };
        audio = new Audio();
        audio.autoplay = true;
        pc.ontrack = function (ev) { audio.srcObject = ev.streams[0]; audio.play().catch(function () {}); };
        pc.onconnectionstatechange = function () {
          if (!pc) return;
          if (pc.connectionState === 'connected' && state !== 'live') {
            state = 'live';
            started = Date.now();
            render('Live · 0:00 — say hello');
            timer = setInterval(function () {
              if (state === 'live') msgEl.textContent = 'Live · ' + fmt(Math.floor((Date.now() - started) / 1000));
            }, 1000);
          } else if (pc.connectionState === 'failed' || pc.connectionState === 'closed' || pc.connectionState === 'disconnected') {
            hangUp(pc.connectionState === 'failed' ? 'Call dropped. Try again.' : 'Call ended.');
          }
        };
        var conn = pc;
        return conn.createOffer()
          .then(function (o) { return conn.setLocalDescription(o); })
          .then(function () { return waitIce(conn); })
          .then(function () {
            if (ended()) return null;
            var data = { source: 'website', page: location.pathname };
            if (who.name) data.name = String(who.name).slice(0, 60);
            if (who.phone) data.phone = String(who.phone).slice(0, 20);
            return fetch(SERVER + '/api/offer', {
              method: 'POST',
              headers: { 'Content-Type': 'application/json' },
              body: JSON.stringify({ sdp: conn.localDescription.sdp, type: conn.localDescription.type, request_data: data }),
            });
          })
          .then(function (r) {
            if (!r) return null;
            if (!r.ok) throw new Error('server ' + r.status);
            return r.json();
          })
          .then(function (ans) {
            if (ans && !ended()) return conn.setRemoteDescription({ sdp: ans.sdp, type: ans.type });
          });
      })
      .catch(function (e) {
        if (ended()) return;
        var denied = e && (e.name === 'NotAllowedError' || e.name === 'SecurityError');
        hangUp(denied ? '🔒 Microphone blocked. Allow it in the address bar, then try again.' : 'Could not connect. Try again in a moment.', true);
      });
  }

  function hangUp(text, isError) {
    attempt++;
    if (timer) { clearInterval(timer); timer = null; }
    if (pc) { try { pc.close(); } catch (e) {} pc = null; }
    if (stream) { stream.getTracks().forEach(function (t) { t.stop(); }); stream = null; }
    if (audio) { audio.srcObject = null; audio = null; }
    state = isError ? 'error' : 'idle';
    render(text || 'Call ended.');
  }

  fab.addEventListener('click', function () {
    openPanel();
    if (state === 'idle' || state === 'error') start();
  });
  xBtn.addEventListener('click', function () { panel.hidden = true; });
  actBtn.addEventListener('click', function () {
    if (state === 'connecting' || state === 'live') hangUp();
    else start();
  });
  window.addEventListener('pagehide', function () { if (pc) hangUp(); });

  render('Tap Start to talk. We use your microphone only during the call.');

  window.KothaCall = {
    identify: function (u) { who = u || {}; },
    open: function () { openPanel(); if (state === 'idle' || state === 'error') start(); },
    hangUp: function () { hangUp(); },
  };
})();
