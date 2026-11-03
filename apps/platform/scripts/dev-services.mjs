import { spawn } from "node:child_process";
import { openDb } from "../services/shared/db.mjs";

const judgeWorkers = Number(process.env.PLATFORM_JUDGE_WORKERS || 8);
if (!Number.isInteger(judgeWorkers) || judgeWorkers < 1 || judgeWorkers > 32) {
  throw new Error("PLATFORM_JUDGE_WORKERS must be an integer from 1 to 32");
}

// Seed once before concurrent workers open the same SQLite database.
openDb().close();

const services = [
  ["platform", "services/platform/server.mjs"],
  ...Array.from({ length: judgeWorkers }, (_, index) => [`judge-${index + 1}`, "services/judge/worker.mjs"]),
  ["llm", "services/llm/server.mjs"],
];
const children = new Map();
const restartTimers = new Set();
let stopping = false;

function launch(name, entry) {
  const child = spawn(process.execPath, [entry], {
    env: process.env,
    stdio: ["ignore", "pipe", "pipe"],
    windowsHide: true,
  });
  children.set(name, child);
  child.stdout.on("data", (chunk) => process.stdout.write(`[${name}] ${chunk}`));
  child.stderr.on("data", (chunk) => process.stderr.write(`[${name}] ${chunk}`));
  child.on("exit", (code, signal) => {
    if (children.get(name) === child) children.delete(name);
    if (stopping) return;
    process.stderr.write(`[${name}] exited (${code ?? signal}); restarting\n`);
    const timer = setTimeout(() => {
      restartTimers.delete(timer);
      if (!stopping) launch(name, entry);
    }, 1000);
    restartTimers.add(timer);
  });
}

for (const [name, entry] of services) launch(name, entry);
console.log(`Started ${judgeWorkers} platform judge workers`);

function shutdown() {
  stopping = true;
  for (const timer of restartTimers) clearTimeout(timer);
  restartTimers.clear();
  for (const child of children.values()) child.kill("SIGTERM");
}
process.on("SIGINT", shutdown);
process.on("SIGTERM", shutdown);
