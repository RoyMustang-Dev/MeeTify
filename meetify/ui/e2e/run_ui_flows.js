const fs = require('fs');
const path = require('path');
const { chromium } = require('playwright');

const BASE_URL = process.env.MEETIFY_UI_BASE_URL || 'http://127.0.0.1:5173';
const ARTIFACT_ROOT = process.env.MEETIFY_ARTIFACT_ROOT || path.resolve(__dirname, '../../artifacts');
const SCREENSHOT_DIR = path.join(ARTIFACT_ROOT, 'screenshots');
const UI_LOG_PATH = path.join(ARTIFACT_ROOT, 'ui-interaction.log');
const PROVIDER_RESULT_PATH = path.join(ARTIFACT_ROOT, 'provider-join-results.json');
const UI_RESULT_PATH = path.join(ARTIFACT_ROOT, 'ui-results.json');

const LINKS = {
  google: 'https://meet.google.com/abu-nxey-xsj',
  zoom: 'https://us04web.zoom.us/j/78487527128?pwd=ynbrSSbjbYB392YWyrnPVJaHMTdDND.1',
  webex: 'https://meet1643.webex.com/meet1643/j.php?MTID=med1e0f1ba89e0c0e12488b7de436cf2e',
};

function ensureDirs() {
  fs.mkdirSync(ARTIFACT_ROOT, { recursive: true });
  fs.mkdirSync(SCREENSHOT_DIR, { recursive: true });
}

function appendLog(message) {
  const line = `[${new Date().toISOString()}] ${message}\n`;
  fs.appendFileSync(UI_LOG_PATH, line);
  console.log(line.trim());
}

async function waitForStatus(page, expected, timeout = 30000) {
  await page.waitForFunction(
    (state) => {
      const pill = document.querySelector('[data-testid="status-pill"]');
      if (!pill) return false;
      return pill.textContent.toLowerCase().includes(state.toLowerCase());
    },
    expected,
    { timeout }
  );
}

async function runAppUiFlow(page, provider, link) {
  const label = provider.toUpperCase();
  appendLog(`Running app UI flow for ${label}`);

  await page.fill('[data-testid="topic-input"]', `codex-summary-meetify-${provider}`);

  if (provider === 'manual') {
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, 'step05_manual_loaded.png'), fullPage: true });
    await page.click('[data-testid="start-auto-btn"]');
  } else {
    await page.fill('[data-testid="meeting-link-input"]', link);
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, `step06_${provider}_link_filled.png`), fullPage: true });
    await page.click('[data-testid="join-link-btn"]');
  }

  await waitForStatus(page, 'Connected', 30000);
  await page.screenshot({
    path: path.join(SCREENSHOT_DIR, provider === 'manual' ? 'step05_recording_connected.png' : `step06_${provider}_connected.png`),
    fullPage: true,
  });

  await page.click('[data-testid="stop-meeting-btn"]');
  await waitForStatus(page, 'Processing', 20000);
  await page.screenshot({
    path: path.join(SCREENSHOT_DIR, provider === 'manual' ? 'step05_processing.png' : `step06_${provider}_processing.png`),
    fullPage: true,
  });

  await waitForStatus(page, 'Idle', 150000);
  await page.screenshot({
    path: path.join(SCREENSHOT_DIR, provider === 'manual' ? 'step05_idle_complete.png' : `step06_${provider}_idle_complete.png`),
    fullPage: true,
  });

  const transitions = await page.$$eval('[data-testid="transition-log"] li', (items) =>
    items.map((item) => item.textContent.trim())
  );

  return {
    provider,
    app_ui: 'connected',
    transitions: transitions.slice(0, 6),
  };
}

async function runAssistantSmoke(page) {
  appendLog('Running assistant smoke query');
  await page.fill('[data-testid="assistant-input"]', 'Summarize key action items from this run in English.');
  await page.click('[data-testid="assistant-send-btn"]');
  await page.waitForFunction(() => {
    const panel = document.querySelector('[data-testid="assistant-response"]');
    const latency = document.querySelector('[data-testid="assistant-latency"]');
    if (!panel || !latency) return false;
    const txt = (panel.textContent || '').trim();
    const latencyTxt = (latency.textContent || '').trim();
    if (!txt || txt.includes('Assistant reply will appear here.')) return false;
    return latencyTxt !== 'Latency: --';
  }, { timeout: 70000 });
  await page.screenshot({ path: path.join(SCREENSHOT_DIR, 'step05_assistant_response.png'), fullPage: true });

  const response = await page.$eval('[data-testid="assistant-response"]', (el) => (el.textContent || '').trim());
  const language = await page.$eval('[data-testid="assistant-language"]', (el) => (el.textContent || '').trim());
  const latency = await page.$eval('[data-testid="assistant-latency"]', (el) => (el.textContent || '').trim());

  return { response: response.slice(0, 500), language, latency };
}

function classifyProviderPage(content, finalUrl, err) {
  if (err) {
    return {
      state: 'blocked',
      reason: `navigation_error:${err}`,
    };
  }

  const lower = (content || '').toLowerCase();
  if (lower.includes('sign in') || lower.includes('log in') || lower.includes('signin')) {
    return { state: 'blocked', reason: 'sign_in_required' };
  }
  if (lower.includes('waiting room') || lower.includes('ask to join') || lower.includes('host has not started')) {
    return { state: 'blocked', reason: 'waiting_room_or_host_unavailable' };
  }
  if (lower.includes('join meeting') || lower.includes('join now') || lower.includes('ask to join')) {
    return { state: 'connected', reason: 'join_surface_detected' };
  }
  return { state: 'blocked', reason: `undetermined_content:${finalUrl}` };
}

async function runProviderBrowserChecks(browser) {
  const context = await browser.newContext({ ignoreHTTPSErrors: true });
  const results = [];

  for (const [provider, url] of Object.entries(LINKS)) {
    const page = await context.newPage();
    let navErr = null;
    try {
      await page.goto(url, { waitUntil: 'domcontentloaded', timeout: 25000 });
      await page.waitForTimeout(3000);
    } catch (err) {
      navErr = err.message;
    }

    const content = navErr ? '' : await page.content();
    const classification = classifyProviderPage(content, page.url(), navErr);
    const screenshotPath = path.join(SCREENSHOT_DIR, `step06_${provider}_provider_page.png`);
    await page.screenshot({ path: screenshotPath, fullPage: true });

    results.push({
      provider,
      url,
      final_url: page.url(),
      ...classification,
      screenshot: screenshotPath,
    });

    appendLog(`Provider ${provider}: ${classification.state} (${classification.reason})`);
    await page.close();
  }

  await context.close();
  fs.writeFileSync(PROVIDER_RESULT_PATH, JSON.stringify(results, null, 2));
  return results;
}

async function run() {
  ensureDirs();
  fs.writeFileSync(UI_LOG_PATH, '');
  appendLog(`Launching browser for UI flow. base_url=${BASE_URL}`);

  const browser = await chromium.launch({ headless: true });
  const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
  const page = await context.newPage();

  const appResults = [];

  try {
    await page.goto(BASE_URL, { waitUntil: 'domcontentloaded', timeout: 30000 });
    await page.waitForSelector('[data-testid="topic-input"]', { timeout: 20000 });
    await page.screenshot({ path: path.join(SCREENSHOT_DIR, 'step05_app_loaded.png'), fullPage: true });

    appResults.push(await runAppUiFlow(page, 'manual'));
    appResults.push(await runAppUiFlow(page, 'google', LINKS.google));
    appResults.push(await runAppUiFlow(page, 'zoom', LINKS.zoom));
    appResults.push(await runAppUiFlow(page, 'webex', LINKS.webex));

    const assistantResult = await runAssistantSmoke(page);
    const providerResults = await runProviderBrowserChecks(browser);

    const output = {
      ok: true,
      base_url: BASE_URL,
      app_results: appResults,
      assistant_result: assistantResult,
      provider_results: providerResults,
      screenshot_dir: SCREENSHOT_DIR,
      ui_log_path: UI_LOG_PATH,
    };

    fs.writeFileSync(UI_RESULT_PATH, JSON.stringify(output, null, 2));
    process.stdout.write(JSON.stringify(output, null, 2));
  } finally {
    await context.close();
    await browser.close();
  }
}

run().catch((error) => {
  appendLog(`UI flow failed: ${error.stack || error.message}`);
  fs.writeFileSync(UI_RESULT_PATH, JSON.stringify({ ok: false, error: error.message }, null, 2));
  process.stderr.write(JSON.stringify({ ok: false, error: error.message }, null, 2));
  process.exit(1);
});
