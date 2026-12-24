import test from "node:test";
import assert from "node:assert/strict";
import { tick } from "../cron-worker/src/index.mjs";

const now = Date.parse("2026-12-24T22:50:00Z");
const previous = { status: "completed", conclusion: "success", created_at: "2026-12-24T22:40:01Z" };
test("skip missing credentials, busy, failed and duplicate slots", async () => {
  assert.match(await tick(now, "", assert.fail), /paused/);
  for (const patch of [{status:"queued"}, {status:"in_progress"}, {conclusion:"failure"}, {created_at:new Date(now).toISOString()}]) {
    const result = await tick(now, "test", async (_, options) => {
      assert.equal(options.method, undefined);
      return Response.json({workflow_runs:[{...previous, ...patch}]});
    });
    assert.match(result, /paused|skipped/);
  }
});
test("dispatch main once only after a successful check", async () => {
  let posts = 0;
  const result = await tick(now, "test", async (url, options) => {
    if (!options.method) return Response.json({workflow_runs:[previous]});
    assert.equal(url, "https://api.github.com/repos/Nwachuya/social-factory/actions/workflows/social-factory.yml/dispatches");
    assert.deepEqual(JSON.parse(options.body), {ref:"main"});
    posts++;
    return new Response(null, {status:204});
  });
  assert.equal(posts, 1);
  assert.equal(result, "dispatched");
  await assert.rejects(tick(now, "test", async () => new Response(null, {status:403})), /run check: 403/);
});
