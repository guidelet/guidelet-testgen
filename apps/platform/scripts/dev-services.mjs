import { spawn } from "node:child_process";

const services = [
  ["platform", "services/platform/server.mjs"],
  ["judge", "services/judge/worker.mjs"],
  ["llm", "services/llm/server.mjs"],
];
const children = services.map(([name, entry]) => {
  const child = spawn(process.execPath, [entry], {
    env: process.env,
    stdio: ["ignore", "pipe", "pipe"],
    windowsHide: true,
  });
  child.stdout.on("data", (chunk) => process.stdout.write(`[${name}] ${chunk}`));
  child.stderr.on("data", (chunk) => process.stderr.write(`[${name}] ${chunk}`));
  return child;
});

function shutdown() {
  for (const child of children) child.kill("SIGTERM");
}
process.on("SIGINT", shutdown);
process.on("SIGTERM", shutdown);
