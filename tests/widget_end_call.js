// Runs web/kotha-call.js with a fake browser: End pressed while the microphone question is open.
// Prints {"ended": offers sent after End + Allow, "normal": offers sent by a normal call, ...}.
const fs = require('fs'), path = require('path'), vm = require('vm');
const code = fs.readFileSync(path.join(__dirname, '..', 'web', 'kotha-call.js'), 'utf8');

function el() {
  const kids = {};
  return {
    dataset: {}, classList: { toggle() {} }, setAttribute() {}, appendChild() {}, addEventListener() {}, remove() {},
    querySelector: (s) => (s === '.kc-dot' ? null : (kids[s] = kids[s] || el())),
  };
}

async function run(steps) {
  const seen = { offers: 0, micStopped: 0, body: null };
  const allow = [];
  class PC {
    constructor() { this.iceGatheringState = 'complete'; this.localDescription = { sdp: 's', type: 'offer' }; }
    addTrack() {} close() {} createDataChannel() { return {}; }
    async createOffer() { return {}; } async setLocalDescription() {} async setRemoteDescription() {}
  }
  const window = { addEventListener() {}, RTCPeerConnection: PC };
  vm.runInNewContext(code, {
    window, RTCPeerConnection: PC, location: { pathname: '/visa' }, console, setTimeout, clearTimeout, setInterval, clearInterval,
    document: { currentScript: { dataset: { server: 'https://bot.example' } }, title: 't', head: el(), body: el(), createElement: el },
    navigator: { mediaDevices: { getUserMedia: () => new Promise((r) => allow.push(r)) } },
    Audio: class {},
    fetch: async (url, o) => { seen.offers++; seen.url = url; seen.body = JSON.parse(o.body); return { ok: true, json: async () => ({}) }; },
  });
  const mic = () => allow.shift()({ getTracks: () => [{ stop() { seen.micStopped++; } }] });
  await steps(window.KothaCall, mic);
  await new Promise((r) => setTimeout(r, 20));
  return seen;
}

(async () => {
  const normal = await run((k, mic) => { k.identify({ name: 'Rina', phone: '01700000000' }); k.open(); mic(); });
  const ended = await run((k, mic) => { k.open(); k.hangUp(); mic(); });
  const again = await run((k, mic) => { k.open(); k.hangUp(); k.open(); mic(); mic(); });
  console.log(JSON.stringify({ normal, ended, again }));
})();
