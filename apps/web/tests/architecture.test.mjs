import assert from "node:assert/strict";
import { readFile, readdir } from "node:fs/promises";
import test from "node:test";
import { fileURLToPath } from "node:url";
import path from "node:path";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");

test("view is split by product feature instead of a PlatformUI monolith", async () => {
  const features = await readdir(path.join(root, "features"));
  assert.deepEqual(
    features.sort(),
    ["current-chat", "generation-progress", "recent-chats", "statement", "submission"],
  );
  const page = await readFile(path.join(root, "features/current-chat/CurrentChatPage.tsx"), "utf8");
  assert.match(page, /RecentChats/);
  assert.match(page, /StatementPane/);
  assert.match(page, /CodeEditorPane/);
  assert.match(page, /useGenerationProgress/);
  assert.doesNotMatch(page, /PlatformUI/);
  const chat = await readFile(path.join(root, "features/current-chat/CurrentChat.tsx"), "utf8");
  const composer = await readFile(path.join(root, "features/current-chat/ChatComposer.tsx"), "utf8");
  assert.doesNotMatch(chat, /NewChatForm/);
  assert.match(composer, /productApi\.startChat/);
  assert.match(composer, /Tin nhắn cho AI harness/);
});

test("KtoxzJudge remains the site shell and AI harness is mounted at chat", async () => {
  const home = await readFile(path.join(root, "app/page.tsx"), "utf8");
  const layout = await readFile(path.join(root, "app/layout.tsx"), "utf8");
  const chat = await readFile(path.join(root, "app/chat/page.tsx"), "utf8");
  const chrome = await readFile(path.join(root, "app/components/SiteChrome.tsx"), "utf8");
  assert.match(home, /HomeDashboard/);
  assert.match(layout, /SiteHeader/);
  assert.match(layout, /SiteFooter/);
  assert.match(chat, /CurrentChatPage/);
  assert.match(chrome, /href="\/chat"/);
});

test("submit availability comes from the backend chat contract", async () => {
  const editor = await readFile(path.join(root, "features/submission/CodeEditorPane.tsx"), "utf8");
  assert.match(editor, /disabled={!chat\?\.submission_enabled \|\| submitting}/);
  assert.match(editor, /submission_block_reason/);
  assert.match(editor, /productApi\.submitCode/);
});

test("API key stays in the server-side proxy", async () => {
  const client = await readFile(path.join(root, "shared/api/client.ts"), "utf8");
  const proxy = await readFile(path.join(root, "app/api/testgen/[...path]/route.ts"), "utf8");
  assert.doesNotMatch(client, /NEXT_PUBLIC_TESTGEN_API_KEY/);
  assert.match(proxy, /process\.env\.TESTGEN_API_KEY/);
});

test("standard judge opens a live per-test verdict box without exposing hidden data", async () => {
  const platform = await readFile(path.join(root, "app/components/PlatformUI.tsx"), "utf8");
  const styles = await readFile(path.join(root, "app/globals.css"), "utf8");
  assert.match(platform, /setJudgeOpen\(true\)/);
  assert.match(platform, /role="dialog"/);
  assert.match(platform, /Test ẩn/);
  assert.match(platform, /result\.elapsedMs/);
  assert.match(platform, /result\.verdict/);
  assert.match(platform, /Không hiển thị input hoặc expected output của test ẩn/);
  assert.doesNotMatch(platform, /result\.(input|expectedOutput)/);
  assert.match(styles, /\.judge-progress-track/);
  assert.match(styles, /\.judge-test\.is-running/);
});
