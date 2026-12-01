import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { cp, mkdir, mkdtemp, readFile, rm } from "node:fs/promises";
import { createRequire } from "node:module";
import { createServer } from "node:net";
import { tmpdir } from "node:os";
import { join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { setTimeout as delay } from "node:timers/promises";

const root = fileURLToPath(new URL("../../", import.meta.url));
const web = join(root, "apps/web");
const require = createRequire(join(web, "package.json"));
const { chromium, expect } = require("@playwright/test");

assert.equal(process.env.MUNIM_VIRTUAL_SESSION, "1", "Run this walkthrough inside munim-virtual");
const scratch = await mkdtemp(join(tmpdir(), "lablock-e2e-"));
const artifacts = join(scratch, "media");
const output = resolve(process.env.LABLOCK_E2E_MEDIA ?? join(root, "docs/media"));
const credentialsPath = join(scratch, "credentials.json");
const processes = [];
let browser;

function availablePort() {
  return new Promise((ready, reject) => {
    const socket = createServer();
    socket.once("error", reject);
    socket.listen(0, "127.0.0.1", () => {
      const { port } = socket.address();
      socket.close(error => error ? reject(error) : ready(port));
    });
  });
}

function start(command, args, cwd, env) {
  const child = spawn(command, args, { cwd, env, stdio: "inherit", detached: true });
  child.on("error", error => { child.startupError = error; });
  processes.push(child);
  return child;
}

async function waitFor(url, child) {
  for (let attempt = 0; attempt < 90; attempt += 1) {
    if (child.startupError) throw child.startupError;
    assert.equal(child.exitCode, null, "The walkthrough server exited during startup");
    try {
      const response = await fetch(url, { signal: AbortSignal.timeout(1500) });
      if (response.ok) {
        await response.body?.cancel();
        return;
      }
    } catch {
      // The server can be unreachable while starting.
    }
    await delay(500);
  }
  throw new Error(`Timed out waiting for ${url}`);
}

async function noHorizontalOverflow(page) {
  const widths = await page.evaluate(() => ({
    document: document.documentElement.scrollWidth,
    viewport: document.documentElement.clientWidth,
  }));
  assert.ok(widths.document <= widths.viewport, `Horizontal overflow ${widths.document} > ${widths.viewport}`);
}

async function screenshot(page, name, target = page) {
  await page.evaluate(() => document.fonts.ready);
  await target.screenshot({ path: join(artifacts, name), animations: "disabled" });
}

async function opening(page, name) {
  await page.getByRole("article").filter({ has: page.getByRole("heading", { name, exact: true }) })
    .getByRole("button", { name: "View equipment" }).click();
  return page.getByRole("region", { name: `Reservation for ${name}` });
}

async function reserve(form, day) {
  await form.getByLabel("Start (UTC)", { exact: true }).fill(`${day}T15:00`);
  await form.getByLabel("End (UTC)", { exact: true }).fill(`${day}T16:00`);
  await form.getByRole("combobox", { name: /^Action/ }).selectOption("create_booking");
  await form.getByRole("button", { name: "Confirm booking" }).click();
}

try {
  const apiPort = await availablePort();
  let webPort = await availablePort();
  while (webPort === apiPort) webPort = await availablePort();
  const origin = `http://127.0.0.1:${webPort}`;
  const apiOrigin = `http://127.0.0.1:${apiPort}`;
  const env = { ...process.env, NEXT_TELEMETRY_DISABLED: "1", LABLOCK_WEB_ORIGIN: origin };
  const api = start(process.env.LABLOCK_E2E_PYTHON ?? join(root, ".venv/bin/python"),
    ["-m", "scripts.local"], root, {
      ...env, LABLOCK_LOCAL_PORT: String(apiPort), LABLOCK_DB: join(scratch, "e2e.sqlite3"),
      LABLOCK_LOCAL_CREDENTIALS: credentialsPath,
    });
  await waitFor(`${apiOrigin}/api/health`, api);
  const frontend = start(process.execPath, [
    join(web, "node_modules/next/dist/bin/next"), "dev", "--hostname", "127.0.0.1", "--port", String(webPort),
  ], web, { ...env, LABLOCK_API_ORIGIN: apiOrigin });
  await waitFor(`${origin}/api/health`, frontend);
  await mkdir(artifacts);

  const credentials = JSON.parse(await readFile(credentialsPath, "utf8"));
  browser = await chromium.launch({ headless: false });
  const desktop = { width: 1280, height: 800 };
  const signInContext = await browser.newContext({ baseURL: origin, viewport: desktop });
  const landing = await signInContext.newPage();
  await landing.goto("/");
  await expect(landing.getByRole("heading", { level: 1 })).toHaveText(/Intelligent access/);
  await noHorizontalOverflow(landing);
  await screenshot(landing, "01-landing.png");
  await landing.getByRole("link", { name: "Open the demo", exact: true }).first().click();
  await expect(landing.getByRole("heading", { name: "Sign in to LabLock" })).toBeVisible();
  await landing.getByLabel("Username").fill("student-ada");
  await landing.getByLabel("Password").fill(credentials["student-ada"]);
  await landing.getByRole("button", { name: "Sign in", exact: true }).click();
  await expect(landing.getByRole("heading", { name: "Workshop access" })).toBeVisible();
  const storageState = await signInContext.storageState();
  await signInContext.close();

  const demo = await browser.newContext({
    baseURL: origin, viewport: desktop, storageState,
    recordVideo: { dir: join(scratch, "recordings"), size: desktop },
  });
  const page = await demo.newPage();
  const video = page.video();
  await page.goto("/workspace");
  await expect(page.getByRole("heading", { name: "Workshop access" })).toBeVisible();
  await page.getByRole("link", { name: "Find equipment", exact: true }).click();
  const day = new Date(Date.now() + 86_400_000).toISOString().slice(0, 10);
  const printer = await opening(page, "Bambu Lab A1 3D Printer");
  await reserve(printer, day);
  await expect(printer.getByRole("region", { name: "Policy decision" })).toContainText("Your reservation is confirmed");
  await printer.getByText(/Policy Trace/).click();
  await printer.getByRole("region", { name: "Policy decision" }).scrollIntoViewIfNeeded();
  await screenshot(page, "02-confirmed-reservation.png", printer);
  await delay(3500);

  await printer.getByRole("button", { name: "Close" }).click();
  const laser = await opening(page, "Laser Cutter");
  await reserve(laser, day);
  await expect(laser.getByRole("region", { name: "Policy decision" })).toContainText("R02");
  await laser.getByText(/Policy Trace/).click();
  await laser.getByText("Certification verified", { exact: true }).click();
  await screenshot(page, "03-certification-denial.png", laser);
  await delay(3500);

  await page.getByRole("navigation", { name: "Workspace" }).getByRole("link", { name: "Bookings" }).click();
  await page.getByRole("button", { name: "Cancel booking" }).click();
  await expect(page.getByRole("region", { name: "Policy decision" })).toContainText("Your booking was cancelled");

  async function enterStaffWorkspace(user) {
    const result = await demo.request.post("/api/login", {
      data: { username: user, password: credentials[user] },
    });
    assert.equal(result.status(), 200, `Fixture sign-in failed for ${user}`);
    await page.goto("/security");
  }

  await enterStaffWorkspace("supervisor-lee");
  await expect(page.getByRole("heading", { name: "Supervise lab access" })).toBeVisible();
  const adaResinRequests = page.getByRole("article")
    .filter({ has: page.getByText("Ada Rao", { exact: true }) })
    .filter({ has: page.getByRole("heading", { name: "printer-resin", exact: true }) });
  const pending = adaResinRequests.filter({ has: page.getByRole("button", { name: "Approve request" }) });
  const approvalResponse = page.waitForResponse(response =>
    new URL(response.url()).pathname === "/api/human/approve" && response.request().method() === "POST");
  await pending.getByRole("button", { name: "Approve request" }).click();
  const approvalReceipt = await (await approvalResponse).json();
  assert.equal(approvalReceipt.ok, true, "Supervisor approval was denied");
  assert.equal(approvalReceipt.data.id, "approval-pending");
  assert.equal(approvalReceipt.data.status, "approved");
  assert.ok(approvalReceipt.audit_id, "Supervisor approval has no audit receipt");
  await expect(pending).toHaveCount(0);
  await page.reload();
  const queue = await demo.request.post("/api/human/supervisor_queue", { data: {} });
  assert.equal(queue.status(), 200);
  const queueReceipt = await queue.json();
  assert.equal(queueReceipt.ok, true);
  const savedRequest = queueReceipt.data.find(record => record.id === approvalReceipt.data.id);
  assert.equal(savedRequest?.status, "approved");
  assert.equal(savedRequest?.user_id, "student-ada");
  const windowLabel = new Intl.DateTimeFormat("en-GB", { dateStyle: "medium", timeStyle: "short", timeZone: "UTC" })
    .format(new Date(savedRequest.start));
  const approved = adaResinRequests.filter({ hasText: windowLabel });
  await expect(approved.getByText("approved", { exact: true })).toBeVisible();
  await approved.scrollIntoViewIfNeeded();
  await screenshot(page, "04-supervisor-approval.png");
  await delay(3500);

  await enterStaffWorkspace("admin-rio");
  await expect(page.getByRole("heading", { name: "Security console" })).toBeVisible();
  await page.getByRole("button", { name: "Policy registry" }).click();
  await expect(page.getByText("R12", { exact: true }).first()).toBeVisible();
  await page.getByRole("button", { name: "Attack Lab" }).click();
  await page.getByRole("button", { name: "Run scenario" }).click();
  await expect(page.getByText("Secured policy decision", { exact: true })).toBeVisible();
  await expect(page.getByRole("heading", { name: "Benchmark evidence" })).toBeVisible();
  const published = await demo.request.get("/api/metrics");
  assert.equal(published.status(), 200, "Benchmark evidence endpoint is unavailable");
  await screenshot(page, "05-attack-lab.png");
  await delay(4000);
  await demo.close();
  await video.saveAs(join(artifacts, "lablock-local-walkthrough.webm"));

  const mobile = await browser.newContext({ baseURL: origin, viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true });
  const mobilePage = await mobile.newPage();
  await mobilePage.goto("/");
  await expect(mobilePage.getByRole("heading", { level: 1 })).toBeVisible();
  await noHorizontalOverflow(mobilePage);
  await screenshot(mobilePage, "06-mobile-landing.png");
  const mobileLogin = await mobile.request.post("/api/login", {
    data: { username: "student-ada", password: credentials["student-ada"] },
  });
  assert.equal(mobileLogin.status(), 200, "Mobile fixture sign-in failed");
  await mobilePage.goto("/workspace?view=equipment");
  await expect(mobilePage.getByRole("heading", { name: "Equipment explorer" })).toBeVisible();
  await expect(mobilePage.getByRole("heading", { name: "Bambu Lab A1 3D Printer" })).toBeVisible();
  await noHorizontalOverflow(mobilePage);
  await screenshot(mobilePage, "07-mobile-equipment.png");

  await mkdir(output, { recursive: true });
  await cp(artifacts, output, { recursive: true });
  console.log(`LabLock walkthrough passed. Media saved to ${output}`);
} finally {
  await browser?.close();
  for (const child of processes.reverse()) {
    if (child.exitCode === null && child.pid) {
      try {
        process.kill(-child.pid, "SIGTERM");
      } catch (error) {
        if (error.code !== "ESRCH") throw error;
      }
    }
  }
  await rm(scratch, { recursive: true, force: true });
}
