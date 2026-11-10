"""Kiểm định structured output của LLM trên toàn bộ llm-raw có trên máy.

Cách chạy (từ gốc repo, dùng venv có jsonschema):
    python scripts/audit_structured_output.py

Phương pháp:
  - Rà mọi file *.request.json / *.txt dưới các thư mục llm-raw (trừ .git).
  - Parse response bằng ĐÚNG parser của hệ thống (_parse_json_locally)
    => lỗi cú pháp đếm ở đây là lỗi parser không cứu được.
  - Validate STRICT response (sau khi parse) theo schemas/llm/<task>.schema.json.
  - Đếm attempt>=2 (lần đầu hỏng phải gọi lại), nhóm theo model / ngày (mtime).
Lưu ý: validate theo schema HIỆN TẠI, nên output chạy bằng schema cũ có thể
bị đếm "vi phạm" dù khi chạy là hợp lệ — xem báo cáo để biết caveat.
"""

from __future__ import annotations

import collections
import datetime
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "src"))

from testgen.infrastructure.llm.ollama import _parse_json_locally  # noqa: E402

try:
    import jsonschema
except ImportError:
    sys.exit("Cần cài jsonschema: pip install jsonschema")

SCHEMA_DIR = os.path.join("schemas", "llm")
schema_cache: dict[str, dict] = {}


def iter_requests(root: str = "."):
    for dirpath, dirnames, filenames in os.walk(root):
        parts = dirpath.split(os.sep)
        if ".git" in parts:
            dirnames[:] = []
            continue
        if "llm-raw" not in parts:
            continue
        for fn in filenames:
            if fn.endswith(".request.json"):
                yield os.path.join(dirpath, fn)


def main() -> None:
    by_model = collections.defaultdict(collections.Counter)
    by_day = collections.defaultdict(collections.Counter)
    by_task = collections.defaultdict(collections.Counter)
    kinds = collections.Counter()
    total = collections.Counter()
    parse_ex: list[tuple[str, str]] = []
    schema_ex: list[tuple[str, str]] = []

    for rp in iter_requests():
        try:
            req = json.load(open(rp, encoding="utf-8"))
        except Exception:
            total["request_unreadable"] += 1
            continue
        tt = req.get("task_type") or "?"
        model = req.get("model") or "?"
        day = datetime.date.fromtimestamp(os.path.getmtime(rp)).isoformat()
        c = by_model[model]
        d = by_day[day]
        t = by_task[tt]
        for cc in (c, d, t, total):
            cc["calls"] += 1
        if (req.get("attempt") or 1) >= 2:
            for cc in (c, d, t, total):
                cc["retry"] += 1

        txt = rp[: -len(".request.json")] + ".txt"
        if not os.path.exists(txt):
            continue
        raw = open(txt, encoding="utf-8", errors="replace").read()
        try:
            obj, _mode = _parse_json_locally(raw)
        except Exception as e:
            for cc in (c, d, t, total):
                cc["parse_fail"] += 1
            if len(parse_ex) < 10:
                parse_ex.append((rp, str(e)[:90]))
            continue

        sf = os.path.join(SCHEMA_DIR, tt + ".schema.json")
        if not os.path.exists(sf):
            continue
        if sf not in schema_cache:
            schema_cache[sf] = json.load(open(sf, encoding="utf-8"))
        try:
            jsonschema.validate(obj, schema_cache[sf])
        except jsonschema.ValidationError as e:
            for cc in (c, d, t, total):
                cc["schema_fail"] += 1
            msg = e.message
            if "Additional properties" in msg:
                kinds["additionalProperties (thêm field ngoài schema)"] += 1
            elif "is a required property" in msg:
                kinds["missing required (thiếu field bắt buộc)"] += 1
            elif "is not of type" in msg:
                kinds["sai kiểu dữ liệu"] += 1
            elif "minimum" in msg or "maximum" in msg:
                kinds["sai giới hạn số"] += 1
            else:
                kinds["khác"] += 1
            if len(schema_ex) < 10:
                schema_ex.append((rp, msg[:110]))

    n = total["calls"]
    print(
        f"TOTAL: {n} calls | parse_fail={total['parse_fail']} ({total['parse_fail'] / n * 100:.1f}%) "
        f"| schema_fail(strict)={total['schema_fail']} ({total['schema_fail'] / n * 100:.1f}%) "
        f"| retry={total['retry']} ({total['retry'] / n * 100:.1f}%)"
    )
    print("\n== THEO MODEL ==")
    for m, cc in sorted(by_model.items(), key=lambda kv: -kv[1]["calls"]):
        print(
            f"  {m:45s} {cc['calls']:5d}  parse={cc['parse_fail']:3d} ({cc['parse_fail'] / cc['calls'] * 100:4.1f}%)  "
            f"schema={cc['schema_fail']:4d} ({cc['schema_fail'] / cc['calls'] * 100:5.1f}%)  retry={cc['retry']}"
        )
    print("\n== THEO NGÀY (mtime) ==")
    for day in sorted(by_day):
        cc = by_day[day]
        print(
            f"  {day}  {cc['calls']:5d}  parse={cc['parse_fail']:3d} ({cc['parse_fail'] / cc['calls'] * 100:4.1f}%)  "
            f"schema={cc['schema_fail']:4d} ({cc['schema_fail'] / cc['calls'] * 100:5.1f}%)  retry={cc['retry']}"
        )
    print("\n== THEO TASK ==")
    for tt, cc in sorted(by_task.items(), key=lambda kv: -kv[1]["calls"]):
        print(
            f"  {tt:35s} {cc['calls']:5d}  parse={cc['parse_fail']:3d}  schema={cc['schema_fail']:4d}  retry={cc['retry']}"
        )
    print("\n== LOẠI VI PHẠM SCHEMA ==")
    for k, v in kinds.most_common():
        print(f"  {v:5d}  {k}")
    print("\n== VÍ DỤ PARSE FAIL ==")
    for p, e in parse_ex:
        print("  ", p, "->", e)
    print("\n== VÍ DỤ SCHEMA FAIL ==")
    for p, e in schema_ex:
        print("  ", p, "->", e)


if __name__ == "__main__":
    main()
