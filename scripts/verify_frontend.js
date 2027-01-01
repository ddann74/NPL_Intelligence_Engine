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
    browser = await chromium.launch();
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
    check('without a key, the page says how to go on', await page.isVisible('#gemini-hint'));
    await page.fill('#url-input', video);
    await page.click('#detect-btn');
    await failed();
    check('a video without a key gives an error, not made-up moments', (await banner()).includes('GEMINI_API_KEY') && !(await types()).length);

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

    await page.click('#check-btn');
    await page.waitForSelector('#check-result h3');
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

    // A stand-in for Chrome's speech service, which headless Chromium does not have.
    await page.evaluate(() => {
      window.SpeechRecognition = class {
        start() {
          setTimeout(() => this.onresult({ resultIndex: 0, results: [Object.assign([{ transcript: 'yellow card for Jones' }], { isFinal: true })] }), 50);
        }
        abort() {}
      };
    });
    await page.click('#live-mic-btn');
    await page.waitForSelector('li.moment[data-type=yellow_card]');
    check('heard speech becomes a moment', await page.isVisible('#live-stop-btn') && await page.isDisabled('#live-mic-btn'));
    await page.click('#live-stop-btn');
    check('listening stops', await page.isHidden('#live-stop-btn') && await page.isEnabled('#live-mic-btn'));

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
