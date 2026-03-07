const fs = require('fs');
const path = require('path');
const { chromium } = require('playwright');

async function classify(page) {
  const html = (await page.content()).toLowerCase();

  if (html.includes('join now') || html.includes('ask to join') || html.includes('join meeting')) {
    return { state: 'join_surface_detected', reason: 'join_controls_visible' };
  }

  if (html.includes('you can\'t join') || html.includes('denied') || html.includes('not allowed')) {
    return { state: 'blocked', reason: 'join_denied' };
  }

  if (html.includes('waiting to be admitted') || html.includes('waiting room')) {
    return { state: 'blocked', reason: 'waiting_room' };
  }

  if (html.includes('meeting details') || html.includes('people') || html.includes('chat with everyone')) {
    return { state: 'joined', reason: 'meeting_ui_detected' };
  }

  return { state: 'blocked', reason: 'undetermined_state' };
}

async function clickAny(page, selectors) {
  for (const selector of selectors) {
    const el = page.locator(selector).first();
    if (await el.count()) {
      try {
        await el.click({ timeout: 3000 });
        return true;
      } catch (_err) {}
    }
  }
  return false;
}

async function run() {
  const meetingUrl = process.argv[2];
  const displayName = process.argv[3] || 'MeetiFy';
  const profileDir = process.argv[4] || path.resolve(process.cwd(), '.meetify-browser-profile');
  const screenshotPath = process.argv[5] || path.resolve(process.cwd(), 'join-worker.png');

  if (!meetingUrl) {
    throw new Error('meeting url is required');
  }

  fs.mkdirSync(path.dirname(screenshotPath), { recursive: true });
  fs.mkdirSync(profileDir, { recursive: true });

  const headless = process.env.MEETIFY_HEADFUL_JOIN === '1' ? false : true;
  const context = await chromium.launchPersistentContext(profileDir, {
    headless,
    ignoreHTTPSErrors: true,
    viewport: { width: 1440, height: 900 },
    permissions: ['microphone', 'camera'],
  });

  const page = await context.newPage();
  let result = {
    state: 'blocked',
    reason: 'unknown',
    final_url: '',
    screenshot: screenshotPath,
  };

  try {
    await page.goto(meetingUrl, { waitUntil: 'domcontentloaded', timeout: 45000 });
    await page.waitForTimeout(3500);

    await clickAny(page, [
      'button:has-text("Use without an account")',
      'button:has-text("Continue without camera and microphone")',
      'button:has-text("Got it")',
      'button:has-text("Dismiss")',
    ]);

    const nameInput = page.locator('input[aria-label*="name" i], input[placeholder*="name" i]').first();
    if (await nameInput.count()) {
      await nameInput.fill(displayName);
    }

    const clickedJoin = await clickAny(page, [
      'button:has-text("Ask to join")',
      'button:has-text("Join now")',
      'button:has-text("Join")',
    ]);

    await page.waitForTimeout(4500);
    const classified = await classify(page);
    result = {
      ...result,
      ...classified,
      final_url: page.url(),
      clicked_join: clickedJoin,
    };

    await page.screenshot({ path: screenshotPath, fullPage: true });
  } finally {
    await context.close();
  }

  process.stdout.write(JSON.stringify(result));
}

run().catch((error) => {
  process.stderr.write(JSON.stringify({ state: 'error', reason: error.message }));
  process.exit(1);
});
