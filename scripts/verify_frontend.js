// Drives the real page in headless Chromium against its own server on port 8123.
//   node scripts/verify_frontend.js [python] [folder for screenshots]
// Needs Node with Playwright. Uses no network beyond localhost: YouTube and fonts are blocked.
const { chromium } = require('playwright');
const { spawn } = require('child_process');
const fs = require('fs');
const os = require('os');
const path = require('path');

const root = path.join(__dirname, '..');
const python = process.argv[2] || 'python3';
const shots = process.argv[3];
const base = 'http://localhost:8123';
const video = 'https://www.youtube.com/watch?v=abcdefghijk';

// An invented SofaScore folder in the system's temp folder: one match, linked to the video above.
const sofa = path.join(os.tmpdir(), 'npl-verify-sofascore');
const team = path.join(sofa, 'team_sydney-united-58_2026');
const match = path.join(team, 'matches', '20260208_a-b_111');
fs.mkdirSync(match, { recursive: true });
fs.writeFileSync(path.join(team, 'match_list.csv'), 'date,home,away,score,event_id\n2026-02-08,Sydney United 58,APIA Leichhardt,2-0,111\n');
fs.writeFileSync(path.join(team, 'videos_user.csv'), 'event_id,video_id\n111,abcdefghijk\n');
fs.writeFileSync(path.join(team, 'video_times_user.csv'), 'event_id,video_id,kickoff_s,second_half_s\n111,abcdefghijk,1200,5000\n');
fs.writeFileSync(path.join(match, 'incidents.csv'),
  'minute,added,type,class,is_home,player,player_in\n17,,goal,regular,True,Al Smith,\n35,,card,yellow,False,Bo Jones,\n60,,goal,regular,True,Al Smith,\n');
fs.writeFileSync(path.join(match, 'lineups.csv'), 'side,player\nhome,Al Smith\naway,Bo Jones\n');

const transcript = [
  '20:00 Kick-off here at Edensor Park', '24:10 Smith shoots, and it is a good save', '25:00 corner to Sydney United',
  '36:40 Smith scores! What a goal! Brilliant from Smith!', '41:00 no goal, the flag is up for offside',
  '55:00 yellow card for Jones, a poor tackle', '1:10:00 <img src=x onerror="window.hacked=1"> a shot from Jones just wide',
  '1:30:00 what a strike, goal',
].join('\n');

const failures = [];
function check(name, ok, detail = '') {
  console.log(`${ok ? 'pass' : 'FAIL'}  ${name}${ok ? '' : `  ${detail}`}`);
  if (!ok) failures.push(name);
}

(async () => {
  const server = spawn(python, ['-m', 'uvicorn', 'app.main:app', '--port', '8123', '--log-level', 'warning'],
    { cwd: root, stdio: 'inherit', env: { ...process.env, SOFASCORE_DIR: sofa, GEMINI_API_KEY: '', NPL_SAMPLE_MODE: '' } });
  let browser;
  try {
    for (let i = 0; i < 50; i += 1) {
      if (await fetch(`${base}/health`).then((r) => r.ok, () => false)) break;
      await new Promise((r) => { setTimeout(r, 200); });
    }
    browser = await chromium.launch({ args: ['--use-fake-device-for-media-stream', '--use-fake-ui-for-media-stream', '--autoplay-policy=no-user-gesture-required'] });
    const page = await browser.newPage({ viewport: { width: 1100, height: 900 } });
    page.setDefaultTimeout(8000);
    const errors = [];
    page.on('pageerror', (e) => errors.push(e.message));
    await page.route((u) => u.protocol.startsWith('http') && u.hostname !== 'localhost', (r) => r.abort());
    const types = () => page.$$eval('li.moment', (n) => n.map((x) => x.dataset.type));
    const banner = () => page.textContent('#status-banner');
    const settle = () => page.waitForTimeout(250);
    const shot = async (name) => { if (shots) await page.screenshot({ path: path.join(shots, `${name}.png`), fullPage: true }); };
    const failed = () => page.waitForFunction(() => document.querySelector('#status-banner').classList.contains('error'));

    await page.goto(base);
    await settle();
    await page.fill('#url-input', 'https://example.com/not-a-video');
    await page.click('#detect-btn');
    await failed();
    check('a wrong link gives an error', (await banner()).includes('valid YouTube') && !(await types()).length);

    check('a wrong link does not offer listening', await page.isHidden('#no-transcript'));

    await page.route('**/analyze_match?*', (r) => r.fulfill({ status: 502, json: { detail: 'This video has no English transcript on YouTube.' } }));
    await page.click('#detect-btn');
    await page.waitForSelector('#fallback-listen-btn', { state: 'visible' });
    await shot('no-transcript');
    await page.click('#fallback-paste-btn');
    check('without a transcript, the page offers listening or pasting', await page.isVisible('#paste-text')
      && (await page.inputValue('#paste-url')) === 'https://example.com/not-a-video');
    await page.unroute('**/analyze_match?*');

    await page.click('[data-tab=paste]');
    await page.fill('#paste-text', transcript);
    await page.fill('#paste-url', video);
    await page.click('#paste-btn');
    await page.waitForSelector('#talk-rows tr');
    const all = await types();
    check('moments are found', ['goal', 'save', 'corner', 'disallowed_goal', 'yellow_card', 'near_miss'].every((t) => all.includes(t)), all);
    check('commentary text cannot run code', !(await page.evaluate(() => window.hacked)) && !(await page.$('li.moment img')));
    await shot('results');

    await page.click('#types-main');
    await settle();
    check('switches hide moments', !(await types()).includes('corner') && (await types()).includes('goal'), await types());
    await page.click('#types-all');
    await page.selectOption('#team-filter', 'APIA Leichhardt');
    await settle();
    check('team filter', JSON.stringify(await types()) === JSON.stringify(['yellow_card', 'shot', 'near_miss']), await types());
    await page.selectOption('#team-filter', '');
    await page.selectOption('#player-filter', 'Al Smith');
    await settle();
    await page.check('#all-mentions');
    await settle();
    check('every mention of a player', (await page.$$('li.moment')).length === 2);
    await page.uncheck('#all-mentions');
    await page.selectOption('#player-filter', '');
    await settle();

    await page.click('li.moment[data-type=goal] .watch');
    const src = await page.getAttribute('#player iframe', 'src');
    check('watch opens the video 10 seconds early', src.includes('/embed/abcdefghijk?start=2190&'), src);
    check('excitement chart', (await page.$$('#bars button')).length === 91 && (await page.$$('#peaks li')).length > 0);

    await page.waitForSelector('#check-result h3');  // runs by itself when the match is in SofaScore
    const result = await page.textContent('#check-result');
    check('SofaScore check', /Missed by the commentary filter \(1\)/.test(result) && /Confirmed \(2\)/.test(result) && /Not in the official record \(1\)/.test(result), result);
    await shot('check');

    await page.click('[data-tab=live]');
    await page.fill('#live-at', '5:00');
    await page.fill('#live-line', 'He scores!');
    await page.press('#live-line', 'Enter');
    await page.waitForFunction(() => document.querySelectorAll('li.moment').length === 1);
    const at = await page.textContent('li.moment .clock');
    check('live line gives a moment at the video position', /^05:0\d$/.test(at), at);
    await page.fill('#live-line', 'No, it will not count');
    await page.click('#live-line-btn');
    await page.waitForSelector('li.moment[data-type=disallowed_goal]');
    check('a later live line corrects the goal', (await types()).length === 1);

    // Listening: real sound capture from Chromium's test microphone, which beeps. The speech model
    // and the YouTube player are stand-ins; each piece of sound is answered with a fixed line.
    const pieces = [];
    let says = 'yellow card for Jones';
    await page.route('**/speech*', (r) => r.fulfill({ json: { state: 'ready' } }));
    await page.route('**/speech/start', (r) => r.fulfill({ json: { state: 'ready' } }));
    await page.route('**/live/*/sound?*', async (r) => {
      const url = new URL(r.request().url());
      const sound = r.request().postDataBuffer();
      let loudest = 0;
      for (let i = 0; i + 1 < sound.length; i += 2) loudest = Math.max(loudest, Math.abs(sound.readInt16LE(i)));
      const seconds = Number(url.searchParams.get('seconds'));
      pieces.push({ seconds, rate: Number(url.searchParams.get('rate')), length: sound.length / 32000, loudest });
      const reply = await fetch(`${base}${url.pathname.replace('/sound', '/lines')}`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ lines: [{ text: says, seconds }] }),
      });
      await r.fulfill({ json: await reply.json() });
    });
    await page.click('#live-mic-btn');
    await page.waitForSelector('#live-stop-btn', { state: 'visible' });
    await page.waitForTimeout(2000);
    check('listening locks the other buttons', await page.isDisabled('#live-mic-btn') && await page.isDisabled('#listen-btn'));
    await page.click('#live-stop-btn');
    await page.waitForSelector('li.moment[data-type=yellow_card]');
    check('microphone sound is sent and becomes a moment', pieces.length === 1 && pieces[0].length > 1 && pieces[0].loudest > 1000, JSON.stringify(pieces));
    await page.waitForSelector('#listening', { state: 'hidden' });
    check('listening stops', await page.isEnabled('#live-mic-btn'));

    pieces.length = 0;
    says = 'Smith scores!';
    await page.route('https://www.youtube.com/iframe_api', (r) => r.fulfill({
      contentType: 'text/javascript',
      body: `window.YT = { Player: class {
        constructor(id, o) { this.base = 2190; this.from = null; window.fakePlayer = this; setTimeout(() => o.events.onReady(), 20); }
        playVideo() { this.from = performance.now(); }
        pause() { this.base = this.getCurrentTime(); this.from = null; }
        getCurrentTime() { return this.base + (this.from === null ? 0 : (performance.now() - this.from) / 1000 * 1.5); }
        getPlayerState() { return this.from === null ? 2 : 1; }
        getPlaybackRate() { return 1.5; }
        destroy() {}
      } }; window.onYouTubeIframeAPIReady();`,
    }));
    await page.evaluate(() => {
      navigator.mediaDevices.getDisplayMedia = () => navigator.mediaDevices.getUserMedia({ audio: true });
    });
    await page.click('[data-tab=video]');
    await page.fill('#url-input', video);
    await page.click('#listen-btn');
    await page.waitForFunction(() => window.fakePlayer && window.fakePlayer.from);
    await page.waitForTimeout(1500);
    await page.evaluate(() => window.fakePlayer.pause());
    await page.waitForTimeout(1000);
    await page.evaluate(() => { window.fakePlayer.base = 3000; window.fakePlayer.playVideo(); });
    await page.waitForTimeout(1500);
    await page.click('#live-stop-btn');
    await page.waitForSelector('#check-result h3');
    check('pausing and skipping keep each piece at its place in the video', pieces.length === 2
      && Math.abs(pieces[0].seconds - 2190) < 1 && Math.abs(pieces[1].seconds - 3000) < 1
      && pieces.every((p) => p.rate === 1.5 && p.length < 2), JSON.stringify(pieces));
    check('the SofaScore check runs when listening ends', /Confirmed \(1\)/.test(await page.textContent('#check-result')), await page.textContent('#check-result'));

    await page.fill('#search-input', 'yellow card');
    await page.click('#search-btn');
    await page.waitForFunction(() => document.querySelector('#summary-line').textContent.includes('result'));
    check('search', (await types()).length > 0 && (await types()).every((t) => t === 'yellow_card'), await types());
    await page.click('#clear-btn');
    check('clear', await page.isVisible('#empty-state') && !(await types()).length);

    await page.setViewportSize({ width: 375, height: 800 });
    await page.click('[data-tab=paste]');
    await page.click('#paste-btn');
    await page.waitForSelector('li.moment');
    await settle();
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth);
    check('no sideways scroll on a phone', overflow <= 0, overflow);
    await shot('phone');

    await page.route('http://localhost:8000/**', (r) => r.abort());
    await page.goto(`file://${path.join(root, 'index.html')}`);
    await page.fill('#url-input', video);
    await page.click('#detect-btn');
    await failed();
    check('without the server, the page says how to start it', (await banner()).includes('run.bat'));
    check('no script errors', !errors.length, errors.join('; '));
  } finally {
    if (browser) await browser.close();
    server.kill();
  }
  console.log(failures.length ? `\n${failures.length} FAILED` : '\nALL PASS');
  process.exitCode = failures.length ? 1 : 0;
})().catch((e) => { console.error(e); process.exitCode = 1; });
