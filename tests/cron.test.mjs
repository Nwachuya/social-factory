import test from "node:test";
import assert from "node:assert/strict";
import { selectDispatchInputs, tick } from "../cron-worker/src/index.mjs";

const slotSingle = Date.parse("2026-12-30T16:15:00Z");
const slotRoundup = Date.parse("2026-12-30T16:45:00Z");
const slotOff = Date.parse("2026-12-30T16:30:00Z");
const previous = { id: 1, status: "completed", conclusion: "success", created_at: "2026-12-30T14:15:05Z" };

test("selectDispatchInputs matches 2h single (:15) and 4h roundup (:45) UTC slots", () => {
  assert.deepEqual(selectDispatchInputs(slotSingle), { project: "openittenders", content_type: "tenders" });
  assert.deepEqual(selectDispatchInputs(slotRoundup), { project: "openittenders", content_type: "roundup" });
  assert.equal(selectDispatchInputs(slotOff), null);
});

test("skip missing credentials, off-slot, busy, and duplicate 15m slots", async () => {
  assert.match(await tick(slotSingle, "", assert.fail), /paused/);
  assert.equal(await tick(slotOff, "test", assert.fail), "skipped: off-slot");
  for (const patch of [{ status: "queued" }, { status: "in_progress" }, { created_at: "2026-12-30T16:15:02Z" }]) {
    const result = await tick(slotSingle, "test", async (_, options) => {
      assert.equal(options.method, undefined);
      return Response.json({ workflow_runs: [{ ...previous, ...patch }] });
    });
    assert.match(result, /skipped/);
  }
});

test("dispatch single tender at :15 and roundup at :45 to social-factory.yml", async () => {
  let posts = 0;
  const res1 = await tick(slotSingle, "test", async (url, options) => {
    if (!options.method) return Response.json({ workflow_runs: [previous] });
    assert.equal(url, "https://api.github.com/repos/Nwachuya/social-factory/actions/workflows/social-factory.yml/dispatches");
    assert.deepEqual(JSON.parse(options.body), {
      ref: "main",
      inputs: { project: "openittenders", content_type: "tenders" },
    });
    posts++;
    return new Response(null, { status: 204 });
  });
  assert.equal(res1, "dispatched:openittenders:tenders");

  const res2 = await tick(slotRoundup, "test", async (url, options) => {
    if (!options.method) return Response.json({ workflow_runs: [previous] });
    assert.deepEqual(JSON.parse(options.body), {
      ref: "main",
      inputs: { project: "openittenders", content_type: "roundup" },
    });
    posts++;
    return new Response(null, { status: 204 });
  });
  assert.equal(res2, "dispatched:openittenders:roundup");
  assert.equal(posts, 2);
});
