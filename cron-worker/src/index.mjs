const workflow = "https://api.github.com/repos/Nwachuya/social-factory/actions/workflows/social-factory.yml";

export async function tick(time, token, request = fetch) {
  if (!token) return "paused: missing dispatch token";
  const headers = {
    Authorization: `Bearer ${token}`,
    Accept: "application/vnd.github+json",
    "User-Agent": "social-factory-cron",
    "Content-Type": "application/json",
  };
  const options = () => ({ headers, redirect: "manual", signal: AbortSignal.timeout(15000) });
  const status = await request(`${workflow}/runs?branch=main&per_page=10`, options());
  if (!status.ok) throw new Error(`GitHub run check: ${status.status}`);
  const { workflow_runs: runs } = await status.json();
  if (!Array.isArray(runs)) throw new Error("Invalid workflow history");
  if (runs.some(run => run.status !== "completed")) return "skipped: busy";
  if (runs.length) {
    if (runs[0].conclusion !== "success") return "paused: manual recovery required";
    const created = Date.parse(runs[0].created_at);
    if (!Number.isFinite(created)) throw new Error("Missing run timestamp");
    if (created >= Math.floor(time / 900000) * 900000) return "skipped: already dispatched";
    const jobs = await request(`https://api.github.com/repos/Nwachuya/social-factory/actions/runs/${runs[0].id}/jobs`, options());
    if (!jobs.ok) throw new Error(`Run evidence: ${jobs.status}`);
    const steps = (await jobs.json()).jobs.flatMap(job => job.steps || []);
    const passed = name => steps.some(step => step.name === name && step.conclusion === "success");
    if (passed("PragueKey 14 verified")) return "complete";
    if (passed("PragueKey waiting for lunch")) {
      const local = new Intl.DateTimeFormat("en-GB", {
        timeZone: "Europe/Prague", weekday: "short", hour: "2-digit", hourCycle: "h23"
      }).formatToParts(time);
      const part = key => local.find(p => p.type === key).value;
      if (["Sat","Sun"].includes(part("weekday")) || +part("hour") < 8 || +part("hour") >= 13)
        return "waiting: outside lunch window";
      const response = await request("https://praguekey.com/api/lunch-today", {redirect:"manual",signal:AbortSignal.timeout(15000)});
      if (!response.ok || !(await response.json()).is_today_board) return "waiting: no fresh menu";
    }
  }
  const result = await request(`${workflow}/dispatches`, {
    ...options(), method: "POST", body: JSON.stringify({ ref: "main", inputs: {project:"praguekey",content_type:"burnin"} }),
  });
  if (!result.ok) throw new Error(`GitHub dispatch: ${result.status}`);
  return "dispatched";
}

export default {
  async scheduled(event, env) {
    event.noRetry();
    console.log(await tick(event.scheduledTime, env.GITHUB_DISPATCH_TOKEN));
  },
};
