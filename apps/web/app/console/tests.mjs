import assert from "node:assert/strict";
import { createServer } from "node:http";
import { execFileSync } from "node:child_process";
import next from "next";
import { chromium } from "playwright-core";

process.env.NEXT_TELEMETRY_DISABLED = "1";
process.env.NODE_ENV = "production";
delete process.env.ONJEON_CONSOLE_FIXTURE_ROLE;
delete process.env.ONJEON_CONSOLE_FIXTURE_FACTORS;
execFileSync(process.execPath, ["node_modules/next/dist/bin/next", "build"], { stdio: "inherit" });
const app = next({ dev: false, hostname: "127.0.0.1" });
const server = createServer(app.getRequestHandler());
let browser;
try {
  await app.prepare();
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  const origin = "http://127.0.0.1:" + server.address().port;
  browser = await chromium.launch({
    executablePath: process.env.CHROME_BIN ?? "/usr/bin/google-chrome",
    args: ["--disable-background-networking"],
  });
  const page = await browser.newPage({ viewport: { width: 1100, height: 800 } });
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  const writes = [];
  await page.route("**/*", (route) => {
    const request = route.request();
    if (request.method() !== "GET" || new URL(request.url()).origin !== origin) {
      writes.push(request.method());
      return route.abort();
    }
    return route.continue();
  });
  await page.setExtraHTTPHeaders({ "X-Role": "policy_owner", "X-Factors": "2" });
  async function visit(route, code = 200) {
    const response = await page.goto(origin + route);
    assert.equal(response.status(), code, route);
    const html = await response.text();
    assert(!/시험 전용 조항|terms\.pdf|draft_inquiry_text|free_text|rule_file|raw_asset_id|[가-힣]+ 발송/.test(html));
    if (code === 200) assert.match(response.headers()["cache-control"], /no-store/);
    return page.locator("body").innerText();
  }

  await visit("/console?role=policy_owner", 404);
  process.env.ONJEON_CONSOLE_FIXTURE_ROLE = "reader";
  process.env.ONJEON_CONSOLE_FIXTURE_FACTORS = "1";
  await visit("/console/quality", 404);
  process.env.ONJEON_CONSOLE_FIXTURE_FACTORS = "2";
  process.env.ONJEON_CONSOLE_FIXTURE_ROLE = "other";
  await visit("/console/quality", 404);
  console.log("console gate PASS · defaults off · second factor required · unknown role denied");

  process.env.ONJEON_CONSOLE_FIXTURE_ROLE = "reader";
  const routes = {
    denominator: "보존 자료", sources: "fixture_direct", changes: "기록된 변경",
    review: "AI 검증 감사", impact: "영향 분석", releases: "시험 배포",
    quality: "승인된 주장", policy: "읽기 전용", gaps: "확보 작업", audit: "감사 기록",
  };
  for (const [name, label] of Object.entries(routes)) {
    const text = await visit("/console/" + name);
    assert(text.includes(label), name);
    assert.equal(await page.locator("[aria-current=page]").count(), 1);
    assert.equal(await page.getByRole("button").count(), 0);
    if (name === "review") {
      for (const word of ["판단 보류", "12쪽 · 12.5, 24, 405.5, 35", "문서 구획 단위", "반례 검사"]) {
        assert(text.includes(word), word);
      }
      const rows = page.locator("section");
      assert.equal(await rows.count(), 3);
      const [left, right] = await rows.first().locator(":scope > div").evaluateAll((items) =>
        items.map((item) => item.getBoundingClientRect().x));
      assert(left < right);
      await page.setViewportSize({ width: 360, height: 740 });
      assert(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
      await page.setViewportSize({ width: 1100, height: 800 });
    }
  }
  await visit("/console/v1/policy", 404);
  await visit("/console/not-a-screen", 404);
  console.log("console screens PASS · 10 routes · 3 projected assertions · bbox beside verdicts · read only");
  process.env.ONJEON_CONSOLE_FIXTURE_ROLE = "operator";
  assert((await visit("/console/policy?role=policy_owner")).includes("읽기 전용"));
  process.env.ONJEON_CONSOLE_FIXTURE_ROLE = "policy_owner";
  await visit("/console/policy");
  await page.getByLabel("실패 기준 횟수").selectOption("4");
  await page.getByRole("button", { name: "차단 연습" }).click();
  assert((await page.getByRole("status").innerText()).includes("열림 · 실패 4회"));
  assert((await visit("/console/policy")).includes("닫힘 · 실패 3회"));
  assert.deepEqual(writes, []);
  assert.deepEqual(errors, []);
  console.log("console policy PASS · owner-only drill · local change resets · no writes");
} catch (error) {
  console.error(error);
  process.exitCode = 1;
} finally {
  await browser?.close();
  server.closeAllConnections();
  server.close();
  await app.close();
}
