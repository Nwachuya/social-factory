const workflow = "https://api.github.com/repos/Nwachuya/social-factory/actions/workflows/social-factory.yml";

export function selectDispatchInputs(time) {
  const dt = new Date(Number.isFinite(time) ? time : Date.now());
  const hour = dt.getUTCHours();
  const minute = dt.getUTCMinutes();
  // Every 2 hours (even hours at :15 UTC) -> Open IT Tenders single tender reel
  if (hour % 2 === 0 && minute === 15) {
    return { project: "openittenders", content_type: "tenders" };
  }
  // Every 4 hours (00, 04, 08, 12, 16, 20 at :45 UTC) -> Open IT Tenders market roundup reel
  if (hour % 4 === 0 && minute === 45) {
    return { project: "openittenders", content_type: "roundup" };
  }
  return null;
}

export async function tick(time, token, request = fetch) {
  if (!token) return "paused: missing dispatch token";
  const inputs = selectDispatchInputs(time);
  if (!inputs) return "skipped: off-slot";

  const headers = {
    Authorization: `Bearer ${token}`,
    Accept: "application/vnd.github+json",
    "User-Agent": "social-factory-cron",
    "Content-Type": "application/json",
    "X-GitHub-Api-Version": "2022-11-28",
  };
  const options = () => ({ headers, redirect: "manual", signal: AbortSignal.timeout(15000) });
  const status = await request(`${workflow}/runs?branch=main&per_page=10`, options());
  if (!status.ok) throw new Error(`GitHub run check: ${status.status}`);
  const { workflow_runs: runs } = await status.json();
  if (!Array.isArray(runs)) throw new Error("Invalid workflow history");
  if (runs.some(run => run.status !== "completed")) return "skipped: busy";
  if (runs.length) {
    const created = Date.parse(runs[0].created_at);
    if (!Number.isFinite(created)) throw new Error("Missing run timestamp");
    if (created >= Math.floor(time / 900000) * 900000) return "skipped: already dispatched";
  }
  const result = await request(`${workflow}/dispatches`, {
    ...options(),
    method: "POST",
    body: JSON.stringify({ ref: "main", inputs }),
  });
  if (!result.ok) throw new Error(`GitHub dispatch: ${result.status}`);
  return `dispatched:${inputs.project}:${inputs.content_type}`;
}

export default {
  async scheduled(event, env) {
    event.noRetry();
    console.log(await tick(event.scheduledTime, env.GITHUB_DISPATCH_TOKEN));
  },
};
