"use client";

import { FormEvent, useEffect, useMemo, useState } from "react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import remarkMath from "remark-math";
import rehypeKatex from "rehype-katex";
import { readJsonResponse } from "@/shared/api/readJsonResponse";
import { AiProblemArchive } from "./AiProblemArchive";

const API = process.env.NEXT_PUBLIC_PLATFORM_API_URL || "";

type User = { username: string; role: "ADMIN" | "USER" };
type Problem = {
  id: string; title: string; statement: string; timeLimitMs: number; memoryLimitMb: number;
  checkerType: "token" | "exact"; testCount: number; totalPoints: number;
};
type Testcase = {
  id: string; ordinal: number; input: string; expectedOutput: string;
  visibility: "hidden" | "sample"; points: number;
};
type TreeNode = "new-problem" | "statement" | "tests" | "new-test" | "import" | `test:${string}`;

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers);
  if (init?.body && !headers.has("content-type")) headers.set("content-type", "application/json");
  const response = await fetch(`${API}${path}`, { credentials: "include", ...init, headers });
  return readJsonResponse<T>(response, path);
}

export function ProblemTreeAdmin() {
  const [archiveView, setArchiveView] = useState(false);
  const [user, setUser] = useState<User | null>(null);
  const [authReady, setAuthReady] = useState(false);
  const [problems, setProblems] = useState<Problem[]>([]);
  const [tests, setTests] = useState<Testcase[]>([]);
  const [selectedProblemId, setSelectedProblemId] = useState("");
  const [selectedNode, setSelectedNode] = useState<TreeNode>("statement");
  const [query, setQuery] = useState("");
  const [message, setMessage] = useState("");
  const [loading, setLoading] = useState(true);

  const selectedProblem = problems.find((problem) => problem.id === selectedProblemId) || null;
  const selectedTest = selectedNode.startsWith("test:") ? tests.find((test) => test.id === selectedNode.slice(5)) || null : null;
  const visibleProblems = useMemo(() => problems.filter((problem) => problem.title.toLowerCase().includes(query.toLowerCase())), [problems, query]);

  async function loadProblems(preferredId?: string) {
    const data = await api<{ problems: Problem[] }>("/api/v1/problems");
    setProblems(data.problems);
    setSelectedProblemId((current) => preferredId || (data.problems.some((item) => item.id === current) ? current : data.problems[0]?.id || ""));
    setLoading(false);
  }

  async function loadTests(problemId: string) {
    const data = await api<{ testcases: Testcase[] }>(`/api/v1/problems/${problemId}/testcases`);
    setTests(data.testcases);
  }

  useEffect(() => {
    api<{ user: User | null }>("/api/v1/auth/me")
      .then((data) => setUser(data.user))
      .finally(() => setAuthReady(true));
  }, []);

  useEffect(() => {
    if (user?.role !== "ADMIN") return;
    api<{ problems: Problem[] }>("/api/v1/problems")
      .then((data) => {
        setProblems(data.problems);
        setSelectedProblemId((current) => (data.problems.some((item) => item.id === current) ? current : data.problems[0]?.id || ""));
        setLoading(false);
      })
      .catch((error) => {
        setMessage(error instanceof Error ? error.message : "Không tải được danh sách bài");
        setLoading(false);
      });
  }, [user?.role]);

  useEffect(() => {
    if (!selectedProblemId || user?.role !== "ADMIN") return;
    const timer = window.setTimeout(() => {
      void loadTests(selectedProblemId).catch((error) => setMessage(error.message));
    }, 0);
    return () => window.clearTimeout(timer);
  }, [selectedProblemId, user?.role]);

  function chooseProblem(problemId: string) {
    setSelectedProblemId(problemId);
    setSelectedNode("statement");
    setMessage("");
  }

  async function createProblem(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = event.currentTarget;
    const data = new FormData(form);
    try {
      const result = await api<{ problem: Problem }>("/api/v1/problems", {
        method: "POST",
        body: JSON.stringify({ title: data.get("title"), statement: data.get("statement"), timeLimitMs: Number(data.get("timeLimitMs")), memoryLimitMb: Number(data.get("memoryLimitMb")), checkerType: data.get("checkerType") }),
      });
      form.reset();
      await loadProblems(result.problem.id);
      setSelectedNode("statement");
      setMessage("Đã tạo bài toán mới.");
    } catch (error) { setMessage(error instanceof Error ? error.message : "Không thể tạo bài"); }
  }

  async function saveProblem(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selectedProblem) return;
    const data = new FormData(event.currentTarget);
    try {
      await api(`/api/v1/problems/${selectedProblem.id}`, {
        method: "PATCH",
        body: JSON.stringify({ title: data.get("title"), statement: data.get("statement"), timeLimitMs: Number(data.get("timeLimitMs")), memoryLimitMb: Number(data.get("memoryLimitMb")), checkerType: data.get("checkerType") }),
      });
      await loadProblems(selectedProblem.id);
      setMessage("Đã lưu đề bài.");
    } catch (error) { setMessage(error instanceof Error ? error.message : "Không thể lưu đề"); }
  }

  async function deleteProblem() {
    if (!selectedProblem || !window.confirm(`Xóa bài “${selectedProblem.title}”?`)) return;
    try {
      await api(`/api/v1/problems/${selectedProblem.id}`, { method: "DELETE" });
      setSelectedProblemId("");
      setSelectedNode("statement");
      await loadProblems();
      setMessage("Đã xóa bài toán.");
    } catch (error) { setMessage(error instanceof Error ? error.message : "Không thể xóa bài"); }
  }

  async function createTest(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selectedProblem) return;
    const form = event.currentTarget;
    const data = new FormData(form);
    try {
      const result = await api<{ testcase: Testcase }>(`/api/v1/problems/${selectedProblem.id}/testcases`, {
        method: "POST",
        body: JSON.stringify({ ordinal: Number(data.get("ordinal")), input: data.get("input"), expectedOutput: data.get("expectedOutput"), points: Number(data.get("points")), visibility: data.get("visibility") }),
      });
      form.reset();
      await Promise.all([loadTests(selectedProblem.id), loadProblems(selectedProblem.id)]);
      setSelectedNode(`test:${result.testcase.id}`);
      setMessage(`Đã tạo testcase ${result.testcase.ordinal}.`);
    } catch (error) { setMessage(error instanceof Error ? error.message : "Không thể tạo testcase"); }
  }

  async function saveTest(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selectedProblem || !selectedTest) return;
    const data = new FormData(event.currentTarget);
    try {
      await api(`/api/v1/testcases/${selectedTest.id}`, {
        method: "PATCH",
        body: JSON.stringify({ ordinal: Number(data.get("ordinal")), input: data.get("input"), expectedOutput: data.get("expectedOutput"), points: Number(data.get("points")), visibility: data.get("visibility") }),
      });
      await Promise.all([loadTests(selectedProblem.id), loadProblems(selectedProblem.id)]);
      setMessage(`Đã lưu testcase ${data.get("ordinal")}.`);
    } catch (error) { setMessage(error instanceof Error ? error.message : "Không thể lưu testcase"); }
  }

  async function deleteTest() {
    if (!selectedProblem || !selectedTest || !window.confirm(`Xóa testcase ${selectedTest.ordinal}?`)) return;
    try {
      await api(`/api/v1/testcases/${selectedTest.id}`, { method: "DELETE" });
      setSelectedNode("tests");
      await Promise.all([loadTests(selectedProblem.id), loadProblems(selectedProblem.id)]);
      setMessage("Đã xóa testcase.");
    } catch (error) { setMessage(error instanceof Error ? error.message : "Không thể xóa testcase"); }
  }

  async function importZip(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!selectedProblem) return;
    const form = event.currentTarget;
    const file = new FormData(form).get("zip");
    if (!(file instanceof File) || !file.size) return setMessage("Hãy chọn file ZIP.");
    try {
      const response = await fetch(`${API}/api/v1/problems/${selectedProblem.id}/testcases/bulk`, { method: "POST", body: file, credentials: "include", headers: { "content-type": "application/zip" } });
      const payload = await response.json() as { imported?: number; created?: number; updated?: number; error?: { message?: string } };
      if (!response.ok) throw new Error(payload.error?.message || "Import thất bại");
      form.reset();
      await Promise.all([loadTests(selectedProblem.id), loadProblems(selectedProblem.id)]);
      setSelectedNode("tests");
      setMessage(`Đã import ${payload.imported} testcase: ${payload.created} mới, ${payload.updated} cập nhật.`);
    } catch (error) { setMessage(error instanceof Error ? error.message : "Không thể import ZIP"); }
  }

  if (!authReady) return <main className="tree-admin-loading">Đang kiểm tra quyền…</main>;
  if (!user) return <main className="auth-gate"><div className="auth-card"><h1>Cần đăng nhập.</h1><p>Đăng nhập bằng account admin để quản lý đề.</p><a className="primary-action" href="/login">Đăng nhập</a></div></main>;
  if (user.role !== "ADMIN") return <main className="auth-gate"><div className="auth-card"><h1>Không đủ quyền.</h1><p>Trang này chỉ dành cho ADMIN.</p></div></main>;

  if (archiveView) return <AiProblemArchive onBack={() => setArchiveView(false)} />;

  return (
    <main className="tree-admin-shell">
      <aside className="problem-tree-sidebar">
        <div className="tree-sidebar-head">
          <div><span className="tree-caption">PROBLEM EXPLORER</span><strong>Kho đề chung</strong></div>
          <button type="button" title="Tạo bài mới" onClick={() => setSelectedNode("new-problem")}>＋</button>
        </div>
        <button className="ai-archive-switch" type="button" onClick={() => setArchiveView(true)}>Đề và chat từ AI của người dùng →</button>
        <input className="tree-search" value={query} onChange={(event) => setQuery(event.target.value)} placeholder="Tìm bài toán…" aria-label="Tìm bài toán" />
        <nav className="problem-tree" aria-label="Cây bài toán">
          {visibleProblems.map((problem) => {
            const open = problem.id === selectedProblemId;
            const problemTests = open ? tests : [];
            return (
              <div className="tree-problem" key={problem.id}>
                <button className={`tree-root ${open ? "active" : ""}`} onClick={() => chooseProblem(problem.id)}>
                  <span>{open ? "▾" : "▸"}</span><strong>{problem.title}</strong><small>{problem.testCount}</small>
                </button>
                {open ? (
                  <div className="tree-branches">
                    <button className={selectedNode === "statement" ? "selected" : ""} onClick={() => setSelectedNode("statement")}><i>├─</i><span>Đề bài.md</span></button>
                    <button className={selectedNode === "tests" ? "selected" : ""} onClick={() => setSelectedNode("tests")}><i>├─</i><span>Testcases</span><small>{tests.length}</small></button>
                    <div className="tree-tests">
                      {problemTests.map((test, index) => (
                        <button className={selectedNode === `test:${test.id}` ? "selected" : ""} key={test.id} onClick={() => setSelectedNode(`test:${test.id}`)}>
                          <i>{index === problemTests.length - 1 ? "└─" : "├─"}</i><span>{String(test.ordinal).padStart(2, "0")}.in/out</span><em className={test.visibility}>{test.visibility === "hidden" ? "H" : "S"}</em>
                        </button>
                      ))}
                    </div>
                    <button className={selectedNode === "new-test" ? "selected tree-add" : "tree-add"} onClick={() => setSelectedNode("new-test")}><i>├─</i><span>＋ Testcase mới</span></button>
                    <button className={selectedNode === "import" ? "selected tree-add" : "tree-add"} onClick={() => setSelectedNode("import")}><i>└─</i><span>⇧ Import ZIP</span></button>
                  </div>
                ) : null}
              </div>
            );
          })}
        </nav>
        <div className="tree-sidebar-foot">{loading ? "Đang tải…" : `${problems.length} bài · ${problems.reduce((sum, item) => sum + item.testCount, 0)} testcase`}</div>
      </aside>

      <section className="tree-editor-area">
        <header className="tree-editor-bar">
          <div><span>ADMIN</span><strong>{selectedNode === "new-problem" ? "Bài mới" : selectedProblem?.title || "Chưa chọn bài"}</strong></div>
          {selectedProblem ? <a href={`/problems/${selectedProblem.id}`}>Mở trang bài ↗</a> : null}
        </header>
        {message ? <div className="tree-message" role="status"><span>{message}</span><button onClick={() => setMessage("")}>×</button></div> : null}
        <div className="tree-editor-content">
          {selectedNode === "new-problem" ? <NewProblemEditor onSubmit={createProblem} /> : null}
          {selectedProblem && selectedNode === "statement" ? <ProblemEditor problem={selectedProblem} onSubmit={saveProblem} onDelete={deleteProblem} /> : null}
          {selectedProblem && selectedNode === "tests" ? <TestOverview problem={selectedProblem} tests={tests} onSelect={(test) => setSelectedNode(`test:${test.id}`)} onAdd={() => setSelectedNode("new-test")} onImport={() => setSelectedNode("import")} /> : null}
          {selectedProblem && selectedNode === "new-test" ? <NewTestEditor nextOrdinal={tests.reduce((max, test) => Math.max(max, test.ordinal), 0) + 1} onSubmit={createTest} /> : null}
          {selectedProblem && selectedNode === "import" ? <ZipEditor onSubmit={importZip} /> : null}
          {selectedProblem && selectedTest ? <TestEditor testcase={selectedTest} onSubmit={saveTest} onDelete={deleteTest} /> : null}
          {!selectedProblem && selectedNode !== "new-problem" ? <EmptyEditor onCreate={() => setSelectedNode("new-problem")} /> : null}
        </div>
      </section>
    </main>
  );
}

function EditorTitle({ badge, title, description }: { badge: string; title: string; description: string }) {
  return <div className="editor-title"><span>{badge}</span><h1>{title}</h1><p>{description}</p></div>;
}

function NewProblemEditor({ onSubmit }: { onSubmit: (event: FormEvent<HTMLFormElement>) => void }) {
  return <form className="tree-form" onSubmit={onSubmit}><EditorTitle badge="NEW" title="Tạo bài toán" description="Tạo node mới trong cây bài tập." /><label>Tiêu đề<input name="title" required /></label><label>Đề bài Markdown<textarea name="statement" required rows={15} placeholder="# Mô tả&#10;&#10;## Input&#10;..." /></label><div className="form-grid"><label>Time limit (ms)<input name="timeLimitMs" type="number" min="50" defaultValue="1000" /></label><label>Memory (MB)<input name="memoryLimitMb" type="number" min="16" defaultValue="256" /></label><label>Checker<select name="checkerType"><option value="token">Token</option><option value="exact">Exact</option></select></label></div><button className="primary-action">Tạo bài</button></form>;
}

function ProblemEditor({ problem, onSubmit, onDelete }: { problem: Problem; onSubmit: (event: FormEvent<HTMLFormElement>) => void; onDelete: () => void }) {
  const [drafts, setDrafts] = useState<Record<string, string>>({});
  const statement = drafts[problem.id] ?? problem.statement;
  return <form className="tree-form problem-edit-form" key={problem.id} onSubmit={onSubmit}><EditorTitle badge="MD" title="Nội dung đề" description="Chỉnh Markdown và cấu hình máy chấm của bài." /><div className="problem-editor-grid"><div className="problem-editor-fields"><label>Tiêu đề<input name="title" required defaultValue={problem.title} /></label><label>Đề bài Markdown<textarea name="statement" required rows={22} value={statement} onChange={(event) => setDrafts((current) => ({ ...current, [problem.id]: event.target.value }))} /></label><div className="form-grid"><label>Time limit (ms)<input name="timeLimitMs" type="number" min="50" defaultValue={problem.timeLimitMs} /></label><label>Memory (MB)<input name="memoryLimitMb" type="number" min="16" defaultValue={problem.memoryLimitMb} /></label><label>Checker<select name="checkerType" defaultValue={problem.checkerType}><option value="token">Token</option><option value="exact">Exact</option></select></label></div></div><article className="markdown-preview"><span>PREVIEW</span><ReactMarkdown remarkPlugins={[remarkGfm, remarkMath]} rehypePlugins={[rehypeKatex]}>{statement}</ReactMarkdown></article></div><div className="tree-form-actions"><button className="primary-action">Lưu đề bài</button><button className="danger-action" type="button" onClick={onDelete}>Xóa bài</button></div></form>;
}

function TestOverview({ problem, tests, onSelect, onAdd, onImport }: { problem: Problem; tests: Testcase[]; onSelect: (test: Testcase) => void; onAdd: () => void; onImport: () => void }) {
  return <div className="tree-form"><EditorTitle badge="TESTS" title={`${tests.length} testcase`} description={`${problem.totalPoints} điểm tổng · chọn một test trong cây hoặc bảng để chỉnh chi tiết.`} /><div className="test-overview-actions"><button className="primary-action" onClick={onAdd}>＋ Testcase</button><button className="secondary-action" onClick={onImport}>⇧ Import ZIP</button></div><div className="test-overview-table"><div className="test-overview-head"><span>Test</span><span>Visibility</span><span>Điểm</span><span>Dữ liệu</span><span /></div>{tests.map((test) => <button key={test.id} onClick={() => onSelect(test)}><strong>{String(test.ordinal).padStart(2, "0")}</strong><em className={test.visibility}>{test.visibility === "hidden" ? "Ẩn" : "Hiện mẫu"}</em><span>{test.points}</span><small>{test.input.length}B in · {test.expectedOutput.length}B out</small><b>→</b></button>)}</div>{!tests.length ? <div className="empty-result"><span>∅</span><p>Chưa có testcase. Thêm thủ công hoặc import ZIP.</p></div> : null}</div>;
}

function NewTestEditor({ nextOrdinal, onSubmit }: { nextOrdinal: number; onSubmit: (event: FormEvent<HTMLFormElement>) => void }) {
  return <form className="tree-form" onSubmit={onSubmit}><EditorTitle badge="NEW TEST" title={`Testcase ${String(nextOrdinal).padStart(2, "0")}`} description="Nhập input và expected output trực tiếp." /><TestFields testcase={{ id: "", ordinal: nextOrdinal, input: "", expectedOutput: "", visibility: "hidden", points: 1 }} /><button className="primary-action">Tạo testcase</button></form>;
}

function TestEditor({ testcase, onSubmit, onDelete }: { testcase: Testcase; onSubmit: (event: FormEvent<HTMLFormElement>) => void; onDelete: () => void }) {
  return <form className="tree-form" key={testcase.id} onSubmit={onSubmit}><EditorTitle badge={testcase.visibility === "hidden" ? "HIDDEN" : "SAMPLE"} title={`Testcase ${String(testcase.ordinal).padStart(2, "0")}`} description="Có thể sửa trực tiếp toàn bộ dữ liệu của testcase này." /><TestFields testcase={testcase} /><div className="tree-form-actions"><button className="primary-action">Lưu testcase</button><button type="button" className="danger-action" onClick={onDelete}>Xóa testcase</button></div></form>;
}

function TestFields({ testcase }: { testcase: Testcase }) {
  return <><div className="test-settings"><label>Số thứ tự<input name="ordinal" type="number" min="1" required defaultValue={testcase.ordinal} /></label><label>Visibility<select name="visibility" defaultValue={testcase.visibility}><option value="hidden">Ẩn — dùng để chấm</option><option value="sample">Hiện — ví dụ công khai</option></select></label><label>Điểm<input name="points" type="number" min="0" required defaultValue={testcase.points} /></label></div><div className="test-data-grid"><label><span>INPUT · .in</span><textarea name="input" rows={18} spellCheck={false} defaultValue={testcase.input} /></label><label><span>EXPECTED OUTPUT · .out</span><textarea name="expectedOutput" rows={18} spellCheck={false} defaultValue={testcase.expectedOutput} /></label></div></>;
}

function ZipEditor({ onSubmit }: { onSubmit: (event: FormEvent<HTMLFormElement>) => void }) {
  return <form className="tree-form zip-editor" onSubmit={onSubmit}><EditorTitle badge="ZIP" title="Import testcase" description="Không dùng manifest. Mỗi số phải có đủ file .in và .out." /><div className="zip-example"><code>01.in</code><code>01.out</code><code>02.in</code><code>02.out</code></div><label className="zip-drop">Chọn file ZIP<input name="zip" type="file" accept=".zip,application/zip" required /><span>Test mới mặc định ẩn và 1 điểm. Import lại giữ nguyên điểm/visibility.</span></label><button className="primary-action">Import ZIP</button></form>;
}

function EmptyEditor({ onCreate }: { onCreate: () => void }) {
  return <div className="tree-empty"><span>∅</span><h1>Chưa có bài toán</h1><p>Tạo bài đầu tiên để bắt đầu cây đề.</p><button className="primary-action" onClick={onCreate}>Tạo bài mới</button></div>;
}
