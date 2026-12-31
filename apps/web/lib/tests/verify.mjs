import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { existsSync, readFileSync, mkdirSync, writeFileSync } from "node:fs";
import { createServer } from "node:http";
import { join } from "node:path";
import next from "next";
import { chromium } from "playwright-core";

const run = process.argv[2] ?? "all";
assert(["all", "coverage", "releases", "public-web-accessibility", "scenario", "status-api"].includes(run));
process.env.NEXT_TELEMETRY_DISABLED = "1";
process.env.NODE_ENV = "production";
if (run === "all" || !existsSync(".next/BUILD_ID")) {
  execFileSync(process.execPath, ["node_modules/next/dist/bin/next", "build"], { stdio: "inherit" });
}
const live = process.env.ONJEON_API_URL;
if (live) assert.match(live, /^http:\/\/127\.0\.0\.1:\d+$/);
if (run === "scenario" || run === "status-api") assert(live, "Set ONJEON_API_URL to the S1 API loopback origin");

async function listen(server) {
  await new Promise((resolve) => server.listen(0, "127.0.0.1", resolve));
  return "http://127.0.0.1:" + server.address().port;
}
function close(server) {
  server.closeAllConnections();
  server.close();
}

const status = {
  release_id: "rel:20261001-1",
  denominator_version: "den:sample-1",
  layers: ["listing", "source_document", "clause", "reference", "price"].map((layer, i) => ({
    layer, acquired_count: [12, 8, 6, 3, 0][i], denominator_count: i === 4 ? 0 : 12,
  })),
  unacquired_reasons: [{ acquisition_status: "blocked", count: 4 }],
  freshness: ["last_attempt", "last_success", "content_checked", "released"].map((measure, i) =>
    ({ measure, freshness: i === 0 ? "fresh" : "stale", count: 3 })),
};
const current = {
  release_id: status.release_id,
  created_at: "2026-10-01T09:00:00Z",
  onto_version: "onto-0.2",
  coverage_summary: { denominator_version: status.denominator_version, layers: status.layers },
};
const gaps = { release_id: status.release_id, items: [{ gap_id: "gap:fixture-1", task_state: "open" }] };
const prior = { ...current, release_id: "rel:20260901-1", created_at: "2026-09-01T09:00:00Z" };
process.env.ONJEON_TEST_HISTORY = JSON.stringify([{ release: current, reason: "source_changed" }, { release: prior }]);

let responses = {};
function reset() {
  responses = { "/v1/coverage-status": structuredClone(status), "/v1/releases/current": current, "/v1/gaps": gaps };
}
reset();
const fixture = createServer(async (req, res) => {
  const path = req.url;
  if (Object.hasOwn(responses, path)) {
    assert.equal(req.method, "GET");
    res.writeHead(200, { "Content-Type": "application/json" });
    return res.end(JSON.stringify(responses[path]));
  }
  if (live && /^\/v1\/(?:scenarios|(?:coverages|evidence)\/[^/?]+)$/.test(path)) {
    let body = "";
    for await (const part of req) body += part;
    const source = await fetch(live + path, {
      method: req.method, body: body || undefined, headers: { "Content-Type": "application/json" },
      redirect: "error", signal: AbortSignal.timeout(3000),
    });
    res.writeHead(source.status, { "Content-Type": "application/json" });
    return res.end(await source.text());
  }
  res.writeHead(404).end();
});
const fixtureOrigin = await listen(fixture);
process.env.ONJEON_API_URL = run === "status-api" ? live : fixtureOrigin;
if (run === "status-api") delete process.env.ONJEON_TEST_HISTORY;
const app = next({ dev: false, hostname: "127.0.0.1" });
const server = createServer(app.getRequestHandler());
let browser;
try {
  await app.prepare();
  const origin = await listen(server);
  const headed = process.env.ONJEON_PRIVATE_X11 === "1";
  browser = await chromium.launch({
    executablePath: process.env.CHROME_BIN ?? "/usr/bin/google-chrome",
    headless: !headed,
    args: ["--force-renderer-accessibility", "--disable-background-networking", "--disable-component-update",
      "--disable-sync", "--no-default-browser-check", "--no-first-run", "--window-size=1280,940"],
  });
  const context = await browser.newContext({ viewport: headed ? null : { width: 640, height: 480 }, locale: "ko-KR" });
  await context.route("**/*", (route) => {
    if (new URL(route.request().url()).origin === origin) return route.continue();
    return route.abort();
  });
  const page = await context.newPage();
  const pageErrors = [];
  page.on("pageerror", (e) => pageErrors.push(e.message));
  const main = page.getByRole("main");
  async function visit(path) {
    const r = await page.goto(origin + path);
    assert.equal(r.status(), 200);
    assert.match(r.headers()["x-robots-tag"], /noindex/);
    assert.equal(await main.count(), 1);
    return main.innerText();
  }
  if (run === "status-api") {
    const response = await fetch(live + "/v1/coverage-status", { redirect: "error" });
    assert.equal(response.status, 200);
    const observed = await response.json();
    const rendered = await visit("/coverage");
    assert(rendered.includes(observed.denominator_version) && rendered.includes(observed.release_id));
    assert(observed.layers.length > 0);
    for (const layer of observed.layers) {
      const numbers = layer.denominator_count > 0
        ? "확보 " + layer.acquired_count + "건 / 대상 " + layer.denominator_count + "건"
        : "대상 없음";
      assert(rendered.includes(numbers), numbers);
    }
    console.log("status-api PASS · loopback aggregate · matched denominator and", observed.layers.length, "layers");
  }
  if (run === "coverage" || run === "all") {
    const text = await visit("/coverage");
    for (const word of ["den:sample-1", "보존 원문", "확보 8건 / 대상 12건", "대상 없음", "접근이 막혀", "확인일이 오래"]) {
      assert(text.includes(word), word);
    }
    const bad = [
      (s) => s.denominator_version = "",
      (s) => s.layers[1].acquired_count = 13,
      (s) => s.layers[2].denominator_count = -1,
      (s) => s.unacquired_reasons[0].acquisition_status = "archived",
      (s) => s.release_id = "rel:changed",
      (s) => s.freshness[0].freshness = "unknown",
    ];
    for (const mutate of bad) {
      mutate(responses["/v1/coverage-status"]);
      const html = await visit("/coverage");
      assert(html.includes("불러오지 못했어요"));
      assert(!html.includes("확보 8건"));
      reset();
    }
    console.log("coverage PASS · 5 layers · reasons separate · zero denominator · 6 invalid responses withheld");
  }
  if (run === "releases" || run === "all") {
    const text = await visit("/coverage/releases");
    assert(text.indexOf(current.release_id) < text.indexOf(prior.release_id));
    assert(text.includes("출처가 바뀌었어요"));
    responses["/v1/releases/current"] = { ...current, release_id: "rel:other" };
    const changed = await visit("/coverage/releases");
    assert(!changed.includes(prior.release_id));
    assert(!changed.includes("출처가 바뀌었어요"));
    reset();
    console.log("releases PASS · 2 snapshots · correction · mismatched history discarded");
  }
  if (run === "public-web-accessibility" || run === "all") {
    await visit("/");
    if (headed) {
      // Only run on a disposable, isolated test display under Xvfb.
      await page.bringToFront();
      const x = (...args) => execFileSync("xdotool", args);
      const wid = x("search", "--onlyvisible", "--name", "온전").toString().trim().split("\n").at(-1);
      assert.match(wid, /^\d+$/);
      x("windowfocus", "--sync", wid);
      x("key", "--delay", "130", "ctrl+0", ...Array(5).fill("ctrl+plus"));
      await page.waitForFunction(() => window.devicePixelRatio === 2, null, { timeout: 5000 });
      console.log("Chrome zoom 200% verified (devicePixelRatio = 2)");
    }
    const cdp = await context.newCDPSession(page);
    const paths = ["/", "/how-it-works", "/principles", "/coverage", "/coverage/releases", "/status", "/support", "/legal/privacy", "/legal/terms"];
    for (const path of paths) {
      const text = await visit(path);
      assert(!/전문가\s*검수|검수\s*완료|전수|모든 상품/.test(text));
      const heading = main.getByRole("heading", { level: 1 });
      assert.equal(await heading.count(), 1);
      assert.equal(await page.evaluate(() => document.documentElement.scrollWidth <= innerWidth), true);
      const tree = await main.ariaSnapshot();
      assert(tree.includes((await heading.innerText()).replaceAll("\n", " ")) || path === "/");
      await page.addScriptTag({ path: "node_modules/axe-core/axe.min.js" });
      const contrast = await page.evaluate(() => {
        const ratio = (x, y) => {
          const lum = (css) => {
            const values = css.match(/\d+/g).slice(0, 3).map((c) => {
              const v = Number(c) / 255;
              return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
            });
            return values[0] * .2126 + values[1] * .7152 + values[2] * .0722;
          };
          const a = lum(x), b = lum(y);
          return (Math.max(a, b) + .05) / (Math.min(a, b) + .05);
        };
        const bg = (element) => {
          const color = getComputedStyle(element).backgroundColor;
          return color === "rgba(0, 0, 0, 0)" ? bg(element.parentElement) : color;
        };
        const text = [], controls = [];
        for (const node of document.querySelectorAll("body *")) {
          if (!node.getClientRects().length) continue;
          const style = getComputedStyle(node);
          if ([...node.childNodes].some((n) => n.nodeType === Node.TEXT_NODE && n.textContent.trim())) {
            text.push(ratio(style.color, bg(node)));
          }
          if (node.matches("input")) controls.push(ratio(style.borderTopColor, bg(node.parentElement)));
          if (node.matches("button, .button")) controls.push(ratio(style.backgroundColor, bg(node.parentElement)));
        }
        return { text: Math.min(...text), controls: controls.length ? Math.min(...controls) : null };
      });
      assert(contrast.text >= 4.5, JSON.stringify(contrast));
      assert(contrast.controls == null || contrast.controls >= 3, JSON.stringify(contrast));
      const issues = await page.evaluate(async () => {
        const result = await window.axe.run({ runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21aa"] } });
        return result.violations.map((item) => [item.id, item.nodes.map((n) => n.target)]);
      });
      assert.deepEqual(issues, [], path + " " + JSON.stringify(issues));
      console.log("route PASS", path, "·", (await heading.innerText()).replaceAll("\n", " "), "· no overflow · axe WCAG A/AA · text", contrast.text.toFixed(2), "controls", contrast.controls?.toFixed(2) ?? "n/a");
      if (process.env.ONJEON_WEB_CAPTURES) {
        const folder = process.env.ONJEON_WEB_CAPTURES;
        mkdirSync(folder, { recursive: true });
        const { contentSize } = await cdp.send("Page.getLayoutMetrics");
        const { data } = await cdp.send("Page.captureScreenshot", {
          format: "png", captureBeyondViewport: true, clip: { ...contentSize, scale: 1 },
        });
        writeFileSync(join(folder, (path === "/" ? "home" : path.slice(1).replaceAll("/", "-")) + ".png"), Buffer.from(data, "base64"));
      }
    }
    const source = readFileSync("../../docs/PRINCIPLES.md", "utf8").split("\n")
      .filter((s) => /^\d+\. /.test(s)).map((s) => s.replace(/^\d+\. /, ""));
    await visit("/principles");
    assert.deepEqual(await main.getByRole("listitem").allInnerTexts(), source);
    await visit("/");
    for (const name of ["본문 바로가기", "온전 홈", "이용 방법", "원칙", "자료 범위"]) {
      await page.keyboard.press("Tab");
      assert(await page.getByRole("link", { name, exact: true }).evaluate((el) => el === document.activeElement), name);
      if (headed) await page.waitForTimeout(280);
    }
    await page.keyboard.press("Enter");
    await page.waitForURL(origin + "/coverage");
    const summary = page.locator("summary");
    if (headed) await page.waitForTimeout(1300);
    await summary.focus();
    if (headed) await page.waitForTimeout(600);
    await page.keyboard.press("Enter");
    assert(await page.locator("details").evaluate((el) => el.open));
    assert((await main.innerText()).includes("gap:fixture-1"));
    if (headed) await page.waitForTimeout(600);
    console.log("public-web-accessibility PASS · 9 routes · title · roles · ordered focus · Enter opens details");
  }
  if (run === "all" || run === "scenario") {
    const { coverage, evidence } = JSON.parse(readFileSync("../../docs/gates/s1/mock/api.json", "utf8"));
    responses["/v1/coverages/" + encodeURIComponent(coverage.cov_id)] = coverage;
    responses["/v1/evidence/" + encodeURIComponent(evidence.ref)] = evidence;
    await visit("/how-it-works");
    const submit = main.getByRole("button", { name: "예시 결과 확인" });
    assert.equal(await submit.count(), 1);
    const limit = coverage.layers[1].lines.find((l) => l.kind === "limit");
    coverage.layers.push({ layer: "limits_renewal", lines: [{ ...limit, dependency: {
      dependency_state: "held", unknown_overlap: [{ ref: "limit", state: "hold" }],
    } }] });
    assert((await visit("/how-it-works")).includes("사례와 원문을 함께 확인할 수 없습니다"));
    assert.equal(await submit.count(), 0);
    coverage.layers.pop();
    coverage.layers[1].lines.find((l) => l.kind === "exclusion").dependency = {
      dependency_state: "held", unknown_overlap: [{ ref: "exclusion", state: "hold" }],
    };
    assert((await visit("/how-it-works")).includes("사례와 원문을 함께 확인할 수 없습니다"));
    assert.equal(await submit.count(), 0);
    reset();
    console.log("held exclusion blocks example PASS");
  }
  if (live && (run === "all" || run === "scenario")) {
    const text = await visit("/how-it-works");
    assert(text.includes("12.5,24,405.5,35"), text);
    const submit = main.getByRole("button", { name: "예시 결과 확인" });
    await submit.click();
    await main.getByRole("status").filter({ hasText: /5,000,000원/ }).waitFor({ timeout: 5000 });
    await main.getByRole("link", { name: "근거 조항 보기" }).click();
    assert(page.url().endsWith("#clause"));
    await main.getByLabel("제외 사유가 있었어요").check();
    assert.equal(await main.getByRole("status").innerText(), "");
    await submit.click();
    await main.getByText(/지급 대상에 해당하지/).waitFor({ timeout: 5000 });
    console.log("scenario PASS · S1 HTTP · confirmed amount · evidence · exclusion clears amount");
  }
  assert.deepEqual(pageErrors, []);
} catch (error) {
  console.error(error);
  process.exitCode = 1;
} finally {
  await browser?.close();
  close(server);
  close(fixture);
  await app.close();
}
