"""Build the preliminary CH2 report (base model vs cloud reference) as a Word file.

Usage (from the repo root):
    uv run -q --with python-docx --with matplotlib python reports/ch2/build_ch2_preliminary.py

Every number is read from reports/ch2/data/ (a snapshot of
output/experiments/ch2-v1/summary/ on KHOI plus the Qwen training report), so
the document can be rebuilt after the fine-tuned arm is added.
"""
from __future__ import annotations

import csv
import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
from docx import Document  # noqa: E402
from docx.enum.table import WD_TABLE_ALIGNMENT  # noqa: E402
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK  # noqa: E402
from docx.oxml import OxmlElement  # noqa: E402
from docx.oxml.ns import qn  # noqa: E402
from docx.shared import Cm, Pt, RGBColor  # noqa: E402

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"
OUT = HERE / "Bao_cao_so_bo_CH2_baseline.docx"
FONT = "Times New Roman"
CHAPTER = 1

SUMMARY = json.loads((DATA / "summary.json").read_text(encoding="utf-8"))
ROWS = list(csv.DictReader((DATA / "rows.csv").open(encoding="utf-8")))
TRAIN = json.loads((DATA / "qwen-lr5e-05-training_report.json").read_text(encoding="utf-8"))
EXPORT = json.loads((DATA / "qwen2.5-coder-7b-base-q8_0.export.json").read_text(encoding="utf-8"))

BASE = "local-qwen2.5-coder-7b-base"
REF = "ref-gemma4-31b-cloud"
ARM_LABEL = {BASE: "Qwen2.5-Coder-7B base", REF: "gemma4:31b-cloud (tham chiếu)"}
NAMES = {
    "p00040": "Affine Cipher", "p00106": "Discounts of Buckwheat", "p00231": "Dangerous Bridge",
    "p00242": "Input Candidates", "p00254": "All Numbers Lead to 6174", "p00257": "Making a Sugoroku",
    "p02548": "ABC179 C – A x B + C", "p02685": "ABC167 E – Colorful Blocks",
    "p02768": "ABC156 D – Bouquet", "p02781": "ABC154 E – Almost Everywhere Zero",
}

doc = Document()
for section in doc.sections:
    section.page_height, section.page_width = Cm(29.7), Cm(21.0)
    section.top_margin = section.bottom_margin = Cm(2.0)
    section.left_margin, section.right_margin = Cm(3.0), Cm(2.0)


def _set_font(style, size, bold=False, italic=False, color=None):
    style.font.name = FONT
    style.font.size = Pt(size)
    style.font.bold = bold
    style.font.italic = italic
    if color is not None:
        style.font.color.rgb = color
    rpr = style.element.get_or_add_rPr()
    fonts = rpr.find(qn("w:rFonts"))
    if fonts is None:
        fonts = OxmlElement("w:rFonts")
        rpr.append(fonts)
    for attr in ("w:asciiTheme", "w:hAnsiTheme", "w:cstheme", "w:eastAsiaTheme"):
        fonts.attrib.pop(qn(attr), None)
    for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
        fonts.set(qn(attr), FONT)


normal = doc.styles["Normal"]
_set_font(normal, 13)
normal.paragraph_format.line_spacing = 1.5
normal.paragraph_format.space_after = Pt(6)
normal.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
normal.paragraph_format.first_line_indent = Cm(1.0)
BLACK = RGBColor(0, 0, 0)
for name, size in (("Heading 1", 16), ("Heading 2", 14), ("Heading 3", 13)):
    style = doc.styles[name]
    _set_font(style, size, bold=True, color=BLACK)
    style.paragraph_format.first_line_indent = Cm(0)
    style.paragraph_format.space_before = Pt(12)
    style.paragraph_format.space_after = Pt(6)
    style.paragraph_format.keep_with_next = True
    style.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.LEFT
doc.styles["Heading 1"].paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
doc.styles["Heading 3"].font.italic = True
caption = doc.styles["Caption"]
_set_font(caption, 12, italic=True, color=BLACK)
caption.paragraph_format.alignment = WD_ALIGN_PARAGRAPH.CENTER
caption.paragraph_format.first_line_indent = Cm(0)
caption.paragraph_format.space_before = Pt(6)
caption.paragraph_format.keep_with_next = True
for list_style in ("List Bullet", "List Number"):
    _set_font(doc.styles[list_style], 13)
    doc.styles[list_style].paragraph_format.first_line_indent = Cm(0)
    doc.styles[list_style].paragraph_format.line_spacing = 1.5

_counter = {"table": 0, "figure": 0}


def p(text="", bold_prefix=None, indent=True, align=None, italic=False):
    para = doc.add_paragraph()
    if not indent:
        para.paragraph_format.first_line_indent = Cm(0)
    if align is not None:
        para.alignment = align
    if bold_prefix:
        para.add_run(bold_prefix).bold = True
    para.add_run(text).italic = italic
    return para


def bullet(text, bold_prefix=None, style="List Bullet"):
    para = doc.add_paragraph(style=style)
    if bold_prefix:
        para.add_run(bold_prefix).bold = True
    para.add_run(text)
    return para


_num = [0]


def restart_numbering():
    _num[0] = 0


def numbered(text, bold_prefix=None):
    _num[0] += 1
    para = doc.add_paragraph()
    fmt = para.paragraph_format
    fmt.first_line_indent = Cm(-0.6)
    fmt.left_indent = Cm(1.2)
    para.add_run(f"{_num[0]}. ")
    if bold_prefix:
        para.add_run(bold_prefix).bold = True
    para.add_run(text)
    return para


def code(text):
    for line in text.strip("\n").split("\n"):
        para = doc.add_paragraph()
        fmt = para.paragraph_format
        fmt.first_line_indent = Cm(0)
        fmt.left_indent = Cm(0.5)
        fmt.line_spacing = 1.0
        fmt.space_after = Pt(0)
        fmt.alignment = WD_ALIGN_PARAGRAPH.LEFT
        run = para.add_run(line)
        run.font.name = "Consolas"
        run.font.size = Pt(9.5)
    doc.paragraphs[-1].paragraph_format.space_after = Pt(6)


def _shade(cell, hex_fill):
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), hex_fill)
    tc_pr.append(shd)


def table(title, header, rows, widths_cm, size=10.5):
    _counter["table"] += 1
    cap = doc.add_paragraph(f"Bảng {CHAPTER}.{_counter['table']}. {title}", style="Caption")
    cap.paragraph_format.keep_with_next = True
    tbl = doc.add_table(rows=1 + len(rows), cols=len(header))
    tbl.style = "Table Grid"
    tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
    for r, values in enumerate([header] + rows):
        for c, value in enumerate(values):
            cell = tbl.cell(r, c)
            cell.width = Cm(widths_cm[c])
            cell.text = ""
            para = cell.paragraphs[0]
            fmt = para.paragraph_format
            fmt.first_line_indent = Cm(0)
            fmt.line_spacing = 1.15
            fmt.space_after = Pt(0)
            fmt.alignment = WD_ALIGN_PARAGRAPH.CENTER if r == 0 or c > 0 else WD_ALIGN_PARAGRAPH.LEFT
            run = para.add_run(str(value))
            run.font.size = Pt(size)
            if r == 0:
                run.bold = True
                _shade(cell, "D9E2F3")
    doc.add_paragraph().paragraph_format.space_after = Pt(0)
    return f"Bảng {CHAPTER}.{_counter['table']}"


def figure(path, title, width_cm=15.5):
    _counter["figure"] += 1
    para = doc.add_paragraph()
    para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    para.paragraph_format.first_line_indent = Cm(0)
    para.paragraph_format.keep_with_next = True
    para.add_run().add_picture(str(path), width=Cm(width_cm))
    doc.add_paragraph(f"Hình {CHAPTER}.{_counter['figure']}. {title}", style="Caption")
    return f"Hình {CHAPTER}.{_counter['figure']}"


def heading(text, level):
    return doc.add_heading(text, level=level)


def page_break():
    doc.add_paragraph().add_run().add_break(WD_BREAK.PAGE)


def _field(para, instr):
    run = para.add_run()
    for kind, text in (("begin", None), (None, instr), ("separate", None)):
        if kind:
            el = OxmlElement("w:fldChar")
            el.set(qn("w:fldCharType"), kind)
        else:
            el = OxmlElement("w:instrText")
            el.set(qn("xml:space"), "preserve")
            el.text = text
        run._r.append(el)
    return run


def _end_field(para):
    end = OxmlElement("w:fldChar")
    end.set(qn("w:fldCharType"), "end")
    para.add_run()._r.append(end)


# ---------- numbers ----------
PER_ARM = SUMMARY["per_arm"]
PAIRED = SUMMARY["paired_vs_baseline"][REF]["metrics"]


def m(arm, key):
    return PER_ARM[arm]["metrics"][key]


def pct(metric, ci=True):
    if metric["mean"] is None:
        return "—"
    text = f"{metric['mean'] * 100:.1f}"
    lo, hi = metric.get("ci95") or (None, None)
    if ci and lo is not None and hi is not None and lo != hi:
        text += f" [{lo * 100:.1f}; {hi * 100:.1f}]"
    return text


def num(metric, digits=1):
    if metric["mean"] is None:
        return "—"
    lo, hi = metric["ci95"]
    return f"{metric['mean']:.{digits}f} [{lo:.{digits}f}; {hi:.{digits}f}]"


def paired(key):
    x = PAIRED[key]
    if x["mean"] is None:
        return ["—", "—", "0/0/0"]
    lo, hi = x["ci95"]
    ci = "—" if lo is None or lo == hi else f"[{lo * 100:+.1f}; {hi * 100:+.1f}]"
    return [f"{x['mean'] * 100:+.1f}", ci, f"{x['wins']}/{x['ties']}/{x['losses']}", str(x["n"])]


def row(arm, pid):
    for r in ROWS:
        if r["arm_id"] == arm and r["problem_id"] == pid:
            return r
    return {}


def f100(value):
    return "—" if value in ("", None) else f"{float(value) * 100:.1f}"


COMPARABLE = SUMMARY["comparable_problems"]
PROBLEMS = sorted({r["problem_id"] for r in ROWS})
TNR_D = PAIRED["tnr_oracle"]

# ---------- figures ----------
FIG_DIR = HERE / "figures"
FIG_DIR.mkdir(exist_ok=True)
plt.rcParams.update({"font.family": "DejaVu Serif", "font.size": 10})


def bar_pair(key, ylabel, path, title):
    pids = [pid for pid in COMPARABLE]
    base = [float(row(BASE, x).get(key) or "nan") * 100 for x in pids]
    ref = [float(row(REF, x).get(key) or "nan") * 100 for x in pids]
    xs = range(len(pids))
    fig, ax = plt.subplots(figsize=(10, 4.2))
    ax.bar([x - 0.2 for x in xs], base, width=0.4, label=ARM_LABEL[BASE], color="#4C78A8")
    ax.bar([x + 0.2 for x in xs], ref, width=0.4, label=ARM_LABEL[REF], color="#F58518")
    ax.set_xticks(list(xs))
    ax.set_xticklabels(pids, rotation=0)
    ax.set_ylabel(ylabel)
    ax.set_ylim(0, 105)
    ax.set_title(title)
    ax.grid(axis="y", alpha=0.3)
    ax.legend(loc="lower right")
    fig.tight_layout()
    fig.savefig(path, dpi=150)
    plt.close(fig)


bar_pair("tnr_oracle", "TNR CodeNet (%)", FIG_DIR / "tnr_per_problem.png",
         "TNR CodeNet theo từng đề (p00257: nhánh base chưa có nhãn oracle)")
bar_pair("valid_input_rate", "Input hợp lệ (%)", FIG_DIR / "valid_input_per_problem.png",
         "Tỷ lệ input hợp lệ theo từng đề")

fig, ax = plt.subplots(figsize=(10, 4.2))
xs = range(len(COMPARABLE))
ax.bar([x - 0.2 for x in xs], [float(row(BASE, x)["cases"]) for x in COMPARABLE], width=0.4,
       label=ARM_LABEL[BASE], color="#4C78A8")
ax.bar([x + 0.2 for x in xs], [float(row(REF, x)["cases"]) for x in COMPARABLE], width=0.4,
       label=ARM_LABEL[REF], color="#F58518")
ax.set_xticks(list(xs))
ax.set_xticklabels(COMPARABLE)
ax.set_ylabel("Số test cuối cùng")
ax.set_title("Số test trong bộ test cuối cùng theo từng đề")
ax.grid(axis="y", alpha=0.3)
ax.legend()
fig.tight_layout()
fig.savefig(FIG_DIR / "cases_per_problem.png", dpi=150)
plt.close(fig)

# ---------- cover ----------
for text, size, bold in (
    ("TRƯỜNG ĐẠI HỌC CÔNG NGHIỆP THÀNH PHỐ HỒ CHÍ MINH", 14, True),
    ("KHOA CÔNG NGHỆ THÔNG TIN", 14, True),
    ("", 13, False), ("", 13, False), ("", 13, False),
    ("BÁO CÁO SƠ BỘ", 16, True),
    ("THỰC NGHIỆM CH2 – ĐỢT 1", 20, True),
    ("MÔ HÌNH SINH TEST CHƯA TINH CHỈNH", 18, True),
    ("SO VỚI MÔ HÌNH THAM CHIẾU", 18, True),
    ("", 13, False),
    ("Thuộc khóa luận: “Xây dựng hệ thống hỗ trợ học lập trình cho sinh viên", 13, False),
    ("sử dụng các cải tiến của LLM”", 13, False),
    ("", 13, False), ("", 13, False), ("", 13, False),
    ("Trạng thái: kết quả sơ bộ – 10/50 đề của cohort, 1 lần lặp", 12, False),
    ("Thực nghiệm: ch2-v1 • dữ liệu chốt lúc 15:19 ngày 06/11/2026", 12, False),
    ("", 13, False), ("", 13, False), ("", 13, False),
    ("TP. Hồ Chí Minh, tháng 11 năm 2026", 13, False),
):
    para = doc.add_paragraph()
    para.alignment = WD_ALIGN_PARAGRAPH.CENTER
    para.paragraph_format.first_line_indent = Cm(0)
    para.paragraph_format.space_after = Pt(0)
    run = para.add_run(text)
    run.bold = bold
    run.font.size = Pt(size)
page_break()

toc_title = doc.add_paragraph()
toc_title.alignment = WD_ALIGN_PARAGRAPH.CENTER
toc_title.paragraph_format.first_line_indent = Cm(0)
r = toc_title.add_run("MỤC LỤC")
r.bold = True
r.font.size = Pt(16)
toc = doc.add_paragraph()
toc.paragraph_format.first_line_indent = Cm(0)
_field(toc, 'TOC \\o "1-3" \\h \\z \\u')
toc.add_run("Nhấn chuột phải → Update Field (hoặc F9) để cập nhật mục lục.").italic = True
_end_field(toc)
page_break()

footer = doc.sections[0].footer.paragraphs[0]
footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
_field(footer, "PAGE")
_end_field(footer)

base_tnr, ref_tnr = m(BASE, "tnr_oracle"), m(REF, "tnr_oracle")
base_valid, ref_valid = m(BASE, "valid_input_rate"), m(REF, "valid_input_rate")
base_cases, ref_cases = m(BASE, "cases"), m(REF, "cases")

# ================= 1. Tóm tắt =================
heading("1. TÓM TẮT KẾT QUẢ", 1)
p("Báo cáo này trình bày kết quả sơ bộ của đợt thực nghiệm đầu tiên cho câu hỏi nghiên cứu CH2: "
  "“mô hình sinh test nhỏ chạy cục bộ, trước và sau khi tinh chỉnh, sinh bộ test tốt đến mức nào so với "
  "mô hình lớn trên cloud?”. Ở đợt này mới có hai nhánh: mô hình Qwen2.5-Coder-7B-Instruct "
  "chưa tinh chỉnh (nhánh baseline, chạy trên GPU RTX A6000) và mô hình gemma4:31b-cloud (nhánh tham chiếu, "
  "đóng vai trò mốc trên). Nhánh Qwen đã tinh chỉnh chưa được chạy; phần đó sẽ được bổ sung ở đợt sau.")
p(f"Thực nghiệm chạy trên {len(PROBLEMS)} đề đầu tiên của cohort đánh giá 50 đề (đã đóng băng từ trước), "
  f"mỗi nhánh một lần lặp. Có {len(COMPARABLE)}/{len(PROBLEMS)} đề so sánh được; đề p00106 bị loại vì "
  "pipeline dừng trước bước sinh test ở cả hai nhánh. Các kết luận chính:")
bullet(f"Mô hình tham chiếu bắt được nhiều bài nộp sai hơn: TNR CodeNet {pct(ref_tnr, False)}% so với "
       f"{pct(base_tnr, False)}% của Qwen-7B base. Chênh lệch ghép cặp trên từng đề là "
       f"{TNR_D['mean'] * 100:+.1f} điểm phần trăm, khoảng tin cậy 95% "
       f"[{TNR_D['ci95'][0] * 100:+.1f}; {TNR_D['ci95'][1] * 100:+.1f}] không chứa 0; tham chiếu thắng "
       f"{TNR_D['wins']}, hòa {TNR_D['ties']}, thua {TNR_D['losses']} đề.", "Kết luận 1. ")
bullet(f"Nút thắt của Qwen-7B base là tính hợp lệ của input: chỉ {pct(base_valid, False)}% input đề xuất "
       f"vượt qua validator, so với {pct(ref_valid, False)}% ở tham chiếu. Hệ quả là mỗi đề Qwen chỉ giữ được "
       f"trung bình {base_cases['mean']:.1f} test, khoảng một nửa so với {ref_cases['mean']:.1f} test của tham chiếu.",
       "Kết luận 2. ")
bullet("Khi so ở cùng số lượng test (TNR@5, TNR@10) chênh lệch ghép cặp giữa hai nhánh nhỏ và khoảng tin cậy "
       "chứa 0. Nghĩa là các test hợp lệ mà Qwen sinh ra không kém rõ rệt về khả năng bắt lỗi; Qwen thua chủ yếu "
       "vì sinh được quá ít test hợp lệ, không phải vì từng test kém.", "Kết luận 3. ")
bullet(f"Đổi lại, tham chiếu có TPR thấp hơn ({pct(m(REF, 'tpr_oracle'), False)}% so với "
       f"{pct(m(BASE, 'tpr_oracle'), False)}%): bộ test lớn hơn đôi khi đánh trượt nhầm bài nộp đúng. "
       "Đây là đánh đổi giữa độ mạnh và độ chính xác của bộ test.", "Kết luận 4. ")
bullet(f"Về chi phí, Qwen-7B chạy cục bộ tốn trung bình {m(BASE, 'test_latency_seconds')['mean']:.0f} giây LLM "
       f"mỗi đề, gấp khoảng {m(BASE, 'test_latency_seconds')['mean'] / m(REF, 'test_latency_seconds')['mean']:.0f} "
       f"lần tham chiếu ({m(REF, 'test_latency_seconds')['mean']:.0f} giây), một phần do GPU đang được "
       "người khác dùng chung.", "Kết luận 5. ")
p("Hàm ý cho bước tinh chỉnh: dữ liệu huấn luyện (serving-sft-v2) gồm các câu trả lời đã được chứng nhận của "
  "mô hình tham chiếu, tức là toàn input hợp lệ. Nếu tinh chỉnh thành công, kỳ vọng thấy rõ nhất là tỷ lệ input "
  "hợp lệ và số test tăng lên, kéo theo TNR CodeNet tăng. Đây là giả thuyết sẽ được kiểm chứng ở đợt tiếp theo.")
p("Lưu ý quan trọng: đây là kết quả sơ bộ trên 9 đề với 1 lần lặp. Khoảng tin cậy còn rộng, nên các con số "
  "chỉ nên dùng để định hướng, chưa phải kết luận cuối cùng của khóa luận.", italic=True)

# ================= 2. Mục tiêu =================
heading("2. MỤC TIÊU VÀ PHẠM VI CỦA ĐỢT THỰC NGHIỆM", 1)
heading("2.1. Câu hỏi nghiên cứu CH2", 2)
p("Hệ thống sinh test case cho bài lập trình gồm hai vai trò LLM. Mô hình sinh code tạo lời giải tham chiếu, "
  "validator, checker và các lời giải sai có chủ đích (mutant). Mô hình sinh test đề xuất input cho test, "
  "sửa input lỗi và rà soát độ phủ. CH2 hỏi: nếu thay mô hình sinh test bằng một mô hình nhỏ (7–8B tham số) "
  "chạy được trên một GPU, rồi tinh chỉnh nó bằng dữ liệu chưng cất từ mô hình lớn, thì chất lượng bộ test "
  "thay đổi thế nào?")
p("Để trả lời công bằng, chỉ được phép thay đổi một biến số là mô hình sinh test. Mô hình sinh code luôn là "
  "gemma4:31b-cloud và phía code được đóng băng (mục 3.3).")
heading("2.2. Phạm vi đợt 1", 2)
table("Phạm vi của đợt thực nghiệm sơ bộ",
      ["Hạng mục", "Đợt 1 (báo cáo này)", "Thiết kế đầy đủ"],
      [["Số đề", "10 đề đầu của cohort", "50 đề cohort"],
       ["Số lần lặp", "1", "3 cho nhánh local"],
       ["Nhánh", "tham chiếu + Qwen base", "tham chiếu + 4 họ × (base, ft)"],
       ["Mục đích", "kiểm tra quy trình, ước lượng baseline", "kết luận CH2"]],
      [4.0, 5.5, 6.5])
p("Đợt 1 có ba mục đích: (1) kiểm tra toàn bộ quy trình đầu-cuối (ghi frozen set, serve mô hình cục bộ, "
  "replay, tổng hợp), (2) có số liệu baseline sớm để báo cáo, và (3) ước lượng thời gian và chi phí cho đợt đầy đủ.")

# ================= 3. Thiết lập =================
heading("3. THIẾT LẬP THỰC NGHIỆM", 1)
heading("3.1. Tổng quan pipeline sinh test", 2)
p("Với mỗi đề, pipeline chạy các bước sau. Phía code (mô hình sinh code) đảm nhận các bước 1–3, "
  "phía test (mô hình đang được đánh giá) đảm nhận bước 4–5:")
restart_numbering()
numbered("Phân tích đề, dựng test model (ràng buộc input, giới hạn sandbox) và sinh nhiều lời giải tham chiếu.")
numbered("Sinh validator (kiểm tra input có thỏa đề không) và checker (so output khi đề cho nhiều đáp án đúng).")
numbered("Sinh mutant: các lời giải sai có chủ đích, dùng để đo độ mạnh của bộ test trong lúc sinh.")
numbered("Mô hình sinh test đề xuất input theo từng vòng (baseline theo độ phủ, rồi adaptive nhắm vào mutant còn sống).")
numbered("Mỗi input được validator kiểm tra, các lời giải tham chiếu chạy để lấy output; input chỉ trở thành test "
         "khi các lời giải đồng thuận (output được chứng nhận). Input lỗi có thể được mô hình sửa lại một lần.")
p("Sau khi có bộ test cuối cùng, bước đánh giá oracle chạy các bài nộp thật trên CodeNet qua bộ test đó (mục 4).")

heading("3.2. Các nhánh (arm)", 2)
table("Cấu hình hai nhánh trong đợt 1",
      ["Thuộc tính", ARM_LABEL[BASE], ARM_LABEL[REF]],
      [["Arm id", BASE, REF],
       ["Mô hình sinh test", "Qwen/Qwen2.5-Coder-7B-Instruct, không adapter", "gemma4:31b-cloud"],
       ["Số tham số", "7B", "31B"],
       ["Backend", "llama.cpp llama-server --jinja", "Ollama cloud"],
       ["Lượng tử hóa", "GGUF Q8_0", "(do nhà cung cấp)"],
       ["Phần cứng", "NVIDIA RTX A6000 48 GB", "cloud"],
       ["Context", "16 384 token (-c 16384)", "256K"],
       ["Mô hình sinh code", "gemma4:31b-cloud (replay)", "gemma4:31b-cloud (ghi frozen)"],
       ["Frozen mode", "replay", "record"]],
      [3.6, 6.4, 6.0], size=10)
p("Nhánh tham chiếu dùng chính gemma4:31b-cloud cho cả hai phía. Nó là mốc trên (upper bound) chứ không phải "
  "đối thủ “cùng phần cứng”: so sánh chính của CH2 là Qwen base với Qwen đã tinh chỉnh.")

heading("3.3. Cơ chế bảo đảm so sánh công bằng", 2)
p("Hệ thống có bốn cơ chế để mọi khác biệt giữa các nhánh chỉ đến từ mô hình sinh test:")
bullet("Mỗi lời gọi LLM phía code được lưu theo khóa (loại task, thứ tự gọi) ở lần chạy nhánh tham chiếu. "
       "Các nhánh sau phát lại (replay) đúng các response đó, nên lời giải tham chiếu, validator, checker, "
       "mutant và test model giống hệt nhau giữa các nhánh. Lần gọi lỗi cũng được replay thành lỗi để thứ tự "
       "các lần gọi sau không bị lệch.", "Đóng băng phía code (frozen set). ")
bullet("Khi mô hình sinh test lỗi, request không được chuyển sang mô hình khác. Lỗi được tính là thất bại của "
       "chính mô hình đang đánh giá.", "Không fallback. ")
bullet("Mỗi vòng có hạn mức cố định 10 input, chạy đủ 2 vòng cộng 1 vòng bổ sung, không dừng sớm. "
       "Mọi nhánh có cùng số cơ hội.", "Ngân sách cố định. ")
bullet("Một đề bị loại khỏi so sánh nếu có nhánh lỗi, nếu phía code bị lệch khỏi frozen set (live_misses > 0), "
       "hoặc nếu tập mutant khác nhau giữa các nhánh (khác fingerprint).", "Quy tắc loại đề. ")
table("Ngân sách và decoding (giống nhau ở cả hai nhánh)",
      ["Tham số", "Giá trị", "Ý nghĩa"],
      [["iterations", "2", "số vòng sinh test chính"],
       ["cases_per_round", "10", "số input đề xuất mỗi vòng"],
       ["top_up_rounds", "1", "vòng bổ sung khi thiếu test"],
       ["input_repair_attempts", "1", "số lần được sửa một input lỗi"],
       ["mutant_replacement_rounds", "4", "số vòng thay mutant không hợp lệ (phía code)"],
       ["fixed_case_quota / early_stop", "true / false", "hạn mức cố định, không dừng sớm"],
       ["temperature", "0.0", "giải mã tất định"],
       ["seed", "42", "seed của lần lặp 0"],
       ["max_output_tokens (test)", "16 384", "giới hạn độ dài trả lời"]],
      [5.0, 3.0, 8.0], size=10)

heading("3.4. Tập đề", 2)
rows_p = []
for pid in PROBLEMS:
    status = "so sánh được" if pid in COMPARABLE else "bị loại"
    rb, rr = row(BASE, pid), row(REF, pid)
    rows_p.append([pid, NAMES.get(pid, ""), "AIZU" if pid.startswith("p00") else "AtCoder",
                   rr.get("oracle_negative_evaluable") or "—", status])
table("Mười đề của đợt 1 (theo thứ tự cohort)",
      ["Mã đề", "Tên đề", "Nguồn", "Số bài nộp sai đánh giá", "Trạng thái"],
      rows_p, [2.0, 6.0, 2.0, 3.0, 3.0], size=10)
p("Cohort 50 đề được rút ngẫu nhiên có seed cố định (ktoxz-evaluation-2026-10-29-v1) và được giữ hoàn toàn "
  "tách biệt khỏi dữ liệu huấn luyện: không đề nào trong cohort xuất hiện trong dataset tinh chỉnh. "
  "Đợt 1 lấy 10 đề đầu theo thứ tự của file cohort, không chọn lọc theo kết quả.")

heading("3.5. Môi trường chạy", 2)
table("Môi trường và phiên bản",
      ["Thành phần", "Chi tiết"],
      [["Máy chạy pipeline", "KHOI (Windows, Docker sandbox, Ollama cho gemma4:31b-cloud)"],
       ["Máy serve mô hình local", "A6000 (Ubuntu 22.04, RTX A6000 48 GB, driver 580)"],
       ["llama.cpp", f"commit {EXPORT['llama_cpp_commit'][:7]}, build từ source với CUDA"],
       ["GGUF baseline", f"qwen2.5-coder-7b-base-q8_0.gguf, sha256 {EXPORT['gguf_sha256'][:16]}…"],
       ["Revision mô hình HF", TRAIN["model"]["resolved_revision"][:16] + "…"],
       ["Kết nối", "SSH reverse tunnel: 127.0.0.1:8080 trên KHOI → llama-server :8091 trên A6000"],
       ["Lệnh serve", "llama-server --jinja -c 16384 -ngl 99 --parallel 1"]],
      [4.5, 11.5], size=10)

# ================= 4. Chỉ số =================
heading("4. ĐỊNH NGHĨA VÀ CÁCH ĐỌC CÁC CHỈ SỐ", 1)
heading("4.1. Oracle CodeNet là gì", 2)
p("Project CodeNet (IBM) chứa hàng triệu bài nộp thật cho các đề AtCoder và AIZU, mỗi bài nộp đã được hệ thống "
  "chấm của trang gốc gán nhãn Accepted, Wrong Answer, Time Limit Exceeded… Các nhãn này là “oracle”: đáp án "
  "chuẩn độc lập, không do pipeline tự quyết định. Với mỗi đề, bước đánh giá lấy tối đa 100 bài nộp có nhãn, "
  "chạy chúng qua bộ test mà mô hình sinh ra, rồi so kết quả với nhãn thật.")
p("Một bài nộp bị xem là “bị bộ test bắt” nếu nó trượt ít nhất một test. Như vậy có bốn trường hợp:")
table("Bốn trường hợp khi đối chiếu bộ test với nhãn CodeNet",
      ["", "Bộ test cho qua", "Bộ test đánh trượt"],
      [["Bài nộp đúng (Accepted)", "đúng: giữ được code đúng (TP)", "sai: oan code đúng (FN)"],
       ["Bài nộp sai (Wrong Answer…)", "sai: để lọt code sai (FP)", "đúng: bắt được code sai (TN)"]],
      [5.0, 5.5, 5.5])

heading("4.2. Nhóm chỉ số chất lượng bộ test", 2)
p("TNR = TN / (TN + FP): trong các bài nộp sai thật, tỷ lệ bị bộ test bắt được. Đây là chỉ số chính, "
  "tương ứng với “tỷ lệ bài nộp sai đã biết bị phát hiện” trong đề cương. Càng cao càng tốt. Ví dụ một đề có "
  "20 bài nộp sai, bộ test bắt được 17 thì TNR = 85%.", "TNR CodeNet (True Negative Rate). ")
p("TPR = TP / (TP + FN): trong các bài nộp đúng thật, tỷ lệ qua được toàn bộ test. Càng cao càng tốt. "
  "TPR thấp nghĩa là bộ test chứa test có expected output sai hoặc input vi phạm ràng buộc của đề, khiến code "
  "đúng bị đánh trượt oan. Với người học, một test oan còn có hại hơn một test yếu.",
  "TPR CodeNet (True Positive Rate). ")
p("Chỉ giữ k test đầu tiên của bộ test (theo đúng thứ tự trong suite) rồi tính TNR. Chỉ số này tách “chất lượng "
  "từng test” ra khỏi “số lượng test”: một mô hình sinh nhiều test có lợi thế tự nhiên ở TNR tổng, còn ở TNR@k "
  "hai mô hình được so ở cùng số test. Đề có ít hơn k test bị bỏ khỏi chỉ số đó, vì thế số đề tính được ở mỗi k "
  "có thể khác nhau giữa các nhánh (xem mục 6.3).", "TNR@k (k = 5, 10, 18). ")
p("Tỷ lệ bắt các mutant do phía code sinh ra. Mutant “dev” được dùng trong lúc sinh test (để định hướng vòng "
  "adaptive) nên gần như luôn bị bắt hết; mutant “kín” (holdout) chỉ dùng để đánh giá. Cấu hình đợt này không "
  "giữ mutant kín nên cột đó trống.", "TNR mutant. ")

heading("4.3. Nhóm chỉ số phễu", 2)
p("Mỗi input mô hình đề xuất phải qua một chuỗi bộ lọc mới thành test. Các chỉ số phễu cho biết input bị rơi "
  "ở đâu, và được tính trên mỗi lần đề xuất (một input bị sửa rồi đề xuất lại được đếm lại).")
table("Các chỉ số phễu",
      ["Chỉ số", "Định nghĩa", "Nếu thấp nghĩa là"],
      [["Input hợp lệ", "% đề xuất không bị validator từ chối và đúng định dạng",
        "mô hình không nắm được ràng buộc/định dạng input"],
       ["Output chứng nhận", "% input hợp lệ mà các lời giải tham chiếu cho cùng output",
        "input chạm vùng các lời giải bất đồng (thường là biên khó)"],
       ["Trùng", "% đề xuất trùng input đã có", "mô hình lặp lại chính nó"],
       ["Acceptance", "% đề xuất trở thành test cuối cùng", "tổng hợp của các bộ lọc trên"]],
      [3.2, 6.6, 6.2], size=10)

heading("4.4. Nhóm chỉ số độ tin cậy và chi phí", 2)
bullet("% lời gọi mô hình sinh test thất bại (timeout, trả rỗng, JSON hỏng không cứu được).", "Gọi LLM lỗi: ")
bullet("% lời gọi phải yêu cầu trả lời lại vì JSON sai định dạng.", "JSON retry: ")
bullet("% lời gọi mà pipeline phải cứu một phần JSON hỏng.", "Salvaged: ")
bullet("số test trong bộ test cuối cùng của mỗi đề.", "Số test: ")
bullet("tổng thời gian chờ mô hình sinh test trên một đề.", "Thời gian LLM test: ")
bullet("tổng token mô hình sinh test sinh ra trên một đề.", "Token sinh: ")

heading("4.5. Khoảng tin cậy và so sánh ghép cặp", 2)
p(f"Các số trong ngoặc vuông là khoảng tin cậy 95% bootstrap ({SUMMARY['bootstrap_iterations']} lần, seed "
  f"{SUMMARY['bootstrap_seed']}), lấy mẫu lại theo đơn vị đề: mỗi lần rút có hoàn lại 9 đề, tính lại trung bình, "
  "rồi lấy phân vị 2,5% và 97,5%. Đơn vị lấy mẫu là đề (không phải bài nộp), vì các bài nộp trong cùng một đề "
  "phụ thuộc lẫn nhau qua cùng một bộ test.")
p("Chênh lệch ghép cặp Δ được tính trên từng đề (tham chiếu trừ baseline) rồi mới lấy trung bình. Cách này "
  "loại được ảnh hưởng của độ khó từng đề và mạnh hơn nhiều so với so hai trung bình riêng. Nếu khoảng tin cậy "
  "của Δ không chứa 0 thì khác biệt được xem là có ý nghĩa ở mức 95%. Cột thắng/hòa/thua đếm số đề mà nhánh "
  "tham chiếu cao hơn, bằng, hay thấp hơn baseline.")

# ================= 5. Kết quả =================
heading("5. KẾT QUẢ", 1)
heading("5.1. Kết quả tổng hợp theo nhánh", 2)
keys = [("TNR CodeNet", "tnr_oracle"), ("TPR CodeNet", "tpr_oracle"), ("TNR@5", "tnr_oracle_at_5"),
        ("TNR@10", "tnr_oracle_at_10"), ("TNR@18", "tnr_oracle_at_18"), ("TNR mutant dev", "tnr_mutant_dev"),
        ("Input hợp lệ", "valid_input_rate"), ("Output chứng nhận", "certified_output_rate"),
        ("Acceptance", "acceptance_rate"), ("Trùng", "duplicate_rate"), ("Độ phủ critical", "coverage_critical"),
        ("Gọi LLM lỗi", "test_call_failure_rate"), ("JSON retry", "test_json_retry_rate"),
        ("Salvaged", "test_salvaged_rate")]
t_main = table("Chỉ số theo nhánh (%, trung bình trên đề, CI95 bootstrap; n = số đề tính được)",
               ["Chỉ số", ARM_LABEL[BASE], "n", ARM_LABEL[REF], "n"],
               [[label, pct(m(BASE, k)), m(BASE, k)["n"], pct(m(REF, k)), m(REF, k)["n"]] for label, k in keys],
               [3.6, 4.8, 1.0, 4.8, 1.0], size=10)
t_cost = table("Chi phí theo nhánh (trung bình trên đề, CI95)",
               ["Chỉ số", ARM_LABEL[BASE], ARM_LABEL[REF]],
               [["Số test", num(m(BASE, "cases")), num(m(REF, "cases"))],
                ["Thời gian LLM test (giây/đề)", num(m(BASE, "test_latency_seconds"), 0),
                 num(m(REF, "test_latency_seconds"), 0)],
                ["Token sinh (token/đề)", num(m(BASE, "test_completion_tokens"), 0),
                 num(m(REF, "test_completion_tokens"), 0)]],
               [5.0, 5.5, 5.5], size=10)

heading("5.2. So sánh ghép cặp", 2)
pk = [("TNR CodeNet", "tnr_oracle"), ("TPR CodeNet", "tpr_oracle"), ("Input hợp lệ", "valid_input_rate"),
      ("Output chứng nhận", "certified_output_rate"), ("TNR@5", "tnr_oracle_at_5"),
      ("TNR@10", "tnr_oracle_at_10"), ("TNR@18", "tnr_oracle_at_18")]
t_pair = table("Chênh lệch ghép cặp: tham chiếu − Qwen base (điểm %)",
               ["Chỉ số", "Δ trung bình", "CI95", "Thắng/hòa/thua", "Số đề"],
               [[label] + paired(k) for label, k in pk], [3.6, 2.8, 4.0, 3.2, 2.0], size=10.5)
p(f"Đọc {t_pair}: chỉ có ba chỉ số có khoảng tin cậy không chứa 0. TNR CodeNet và Input hợp lệ nghiêng về "
  "tham chiếu, còn TPR CodeNet nghiêng về Qwen base. Ở TNR@5 và TNR@10 khoảng tin cậy chứa 0, tức chưa phân "
  "biệt được hai nhánh khi so ở cùng số test.")

heading("5.3. Kết quả theo từng đề", 2)
per = []
for pid in PROBLEMS:
    rb, rr = row(BASE, pid), row(REF, pid)
    per.append([pid, f100(rb.get("tnr_oracle")), f100(rr.get("tnr_oracle")),
                f100(rb.get("tpr_oracle")), f100(rr.get("tpr_oracle")),
                f100(rb.get("valid_input_rate")), f100(rr.get("valid_input_rate")),
                rb.get("cases", "—"), rr.get("cases", "—")])
t_per = table("Kết quả theo từng đề (%; B = Qwen base, R = tham chiếu)",
              ["Đề", "TNR B", "TNR R", "TPR B", "TPR R", "Hợp lệ B", "Hợp lệ R", "Test B", "Test R"],
              per, [1.8, 1.6, 1.6, 1.6, 1.6, 1.9, 1.9, 1.6, 1.6], size=9.5)
f_tnr = figure(FIG_DIR / "tnr_per_problem.png", "TNR CodeNet theo từng đề")
f_valid = figure(FIG_DIR / "valid_input_per_problem.png", "Tỷ lệ input hợp lệ theo từng đề")
f_cases = figure(FIG_DIR / "cases_per_problem.png", "Số test cuối cùng theo từng đề")

heading("5.4. Phân tích phễu: input bị loại ở đâu", 2)
funnel = []
for pid in COMPARABLE:
    rb, rr = row(BASE, pid), row(REF, pid)
    funnel.append([pid, rb["proposals"], rb["rejected_invalid_input"], rb["rejected_output"], rb["cases"],
                   rr["proposals"], rr["rejected_invalid_input"], rr["rejected_output"], rr["cases"]])
table("Phễu theo đề: số đề xuất → bị loại vì input → bị loại vì output → test cuối",
      ["Đề", "Đề xuất B", "Loại input B", "Loại output B", "Test B",
       "Đề xuất R", "Loại input R", "Loại output R", "Test R"],
      funnel, [1.7, 1.7, 1.8, 1.8, 1.5, 1.7, 1.8, 1.8, 1.5], size=9)
p("Gần như toàn bộ thất thoát của Qwen base nằm ở bước validator. Lỗi output (các lời giải tham chiếu bất "
  "đồng) rất hiếm ở cả hai nhánh. Hai đề tệ nhất là p00231 (Dangerous Bridge: 33/34 input bị loại, chỉ còn "
  "1 test) và p00242 (Input Candidates: 22/24 bị loại, còn 1 test). Đây là những đề có định dạng input nhiều "
  "khối hoặc kết thúc bằng dòng 0 – kiểu định dạng mà mô hình nhỏ dễ sinh sai.")

# ================= 6. Thảo luận =================
heading("6. PHÂN TÍCH VÀ THẢO LUẬN", 1)
heading("6.1. Nút thắt là tính hợp lệ của input", 2)
p(f"{t_main} và {f_valid} cho thấy Qwen base chỉ đạt {pct(base_valid, False)}% input hợp lệ, với độ dao động "
  "rất lớn giữa các đề (từ khoảng 3% ở p00231 đến 96% ở p02685). Khi input bị loại, pipeline không có test để "
  "giữ, nên số test cuối cùng giảm theo (" + f_cases + "). Bộ test ít test thì bắt được ít bài nộp sai hơn – "
  "đây là cơ chế chính dẫn tới chênh lệch TNR " + f"{TNR_D['mean'] * 100:+.1f}" + " điểm.")
p("Các đề có tỷ lệ hợp lệ cao (p02685, p00040) cho TNR của Qwen gần bằng tham chiếu; các đề có tỷ lệ hợp lệ "
  "thấp (p00231, p00242) cho TNR thấp hẳn. Mối liên hệ này nhất quán trên từng đề, ủng hộ cách giải thích "
  "“thiếu test hợp lệ” hơn là “test kém”.")
heading("6.2. Đánh đổi TNR – TPR", 2)
p(f"Tham chiếu có TPR {pct(m(REF, 'tpr_oracle'), False)}%, thấp hơn Qwen base "
  f"({pct(m(BASE, 'tpr_oracle'), False)}%); chênh lệch ghép cặp có ý nghĩa và tham chiếu không thắng đề nào. "
  "Nguyên nhân hợp lý nhất là bộ test lớn hơn có xác suất cao hơn chứa một test mà expected output chỉ được "
  "các lời giải tham chiếu “đồng thuận” chứ chưa được chứng minh đúng, hoặc một test chạm giới hạn thời gian "
  "của một số bài nộp đúng nhưng chậm. Qwen ít test nên ít rủi ro này. Vì vậy TPR cao của Qwen không phải là "
  "ưu điểm về chất lượng, mà là hệ quả của việc có ít test.")
heading("6.3. Cách đọc TNR@k cho đúng", 2)
p(f"Nhìn {t_main}, TNR@5 của Qwen ({pct(m(BASE, 'tnr_oracle_at_5'), False)}%) cao hơn tham chiếu "
  f"({pct(m(REF, 'tnr_oracle_at_5'), False)}%). Con số này dễ gây hiểu lầm: Qwen chỉ có "
  f"{m(BASE, 'tnr_oracle_at_5')['n']} đề đủ 5 test, trong khi tham chiếu có {m(REF, 'tnr_oracle_at_5')['n']} đề. "
  "Những đề Qwen sinh đủ test thường là đề dễ hơn, nên trung bình theo nhánh bị thiên lệch chọn mẫu. Con số "
  f"đúng để so là chênh lệch ghép cặp trên các đề cả hai cùng có đủ k test ({t_pair}): TNR@5 "
  f"{paired('tnr_oracle_at_5')[0]} và TNR@10 {paired('tnr_oracle_at_10')[0]} điểm, khoảng tin cậy đều chứa 0. "
  "Kết luận hợp lý: ở cùng số test, chưa thấy khác biệt rõ về chất lượng.")
heading("6.4. Chi phí", 2)
p(f"Theo {t_cost}, Qwen base tốn nhiều thời gian và token hơn trên mỗi đề dù sinh ít test hơn. Lý do là phần lớn "
  "token rơi vào các input bị loại và các lượt sửa input. Thời gian còn bị ảnh hưởng bởi việc GPU A6000 đang có "
  "process của người khác dùng song song (khoảng 28 GB VRAM, 100% tải) trong suốt đợt chạy. Số đo thời gian vì thế "
  "chỉ mang tính tham khảo, chưa dùng để so sánh hiệu năng.")
heading("6.5. Ý nghĩa đối với bước tinh chỉnh", 2)
p("Kết quả baseline xác định rõ mục tiêu của tinh chỉnh: tăng tỷ lệ input hợp lệ. Dataset serving-sft-v2 được "
  "xây đúng cho mục tiêu này: mỗi mẫu là một prompt thật của pipeline (bit-identical với lúc serve) kèm câu trả lời "
  "của mô hình tham chiếu đã được lọc chỉ giữ các case được chứng nhận. Nếu tinh chỉnh hiệu quả, nhánh Qwen-ft "
  "được kỳ vọng có tỷ lệ hợp lệ và số test cao hơn base, kéo theo TNR CodeNet tăng; đồng thời cần theo dõi TPR "
  "có giảm theo hay không.")

# ================= 7. Finetune =================
heading("7. TRẠNG THÁI TINH CHỈNH", 1)
ms = TRAIN["data"]["manifest_summary"]
cfg = TRAIN["training"]
heading("7.1. Dữ liệu huấn luyện serving-sft-v2", 2)
table("Tóm tắt dataset serving-sft-v2",
      ["Thuộc tính", "Giá trị"],
      [["Teacher", "gemma4:31b-cloud"],
       ["Số run teacher / nhóm đề", f"{ms['run_count']} / {ms['problem_group_count']}"],
       ["Số mẫu", f"{ms['sample_count']} (train {ms['split_counts']['train']}, validation "
                  f"{ms['split_counts']['validation']}, test {ms['split_counts']['test']})"],
       ["Task", f"generate_baseline_cases {ms['task_counts']['generate_baseline_cases']}, "
                f"generate_adaptive_cases {ms['task_counts']['generate_adaptive_cases']}"],
       ["Chia tập", "70/10/20 theo nhóm đề, tối đa 8 mẫu cho mỗi (đề, task)"],
       ["Tách cohort", "không đề nào trong cohort 50 đề có mặt trong dataset"],
       ["template_drift bị loại", str(ms["rejection_counts"].get("template_drift", 0))]],
      [5.0, 11.0], size=10)
heading("7.2. Lần huấn luyện Qwen2.5-Coder-7B, LR 5e-5", 2)
p("Ma trận huấn luyện đầy đủ gồm 3 họ mô hình × 3 learning rate. Theo yêu cầu, ma trận đã được dừng sau khi "
  "lần chạy đầu tiên (Qwen, LR 5e-5) hoàn tất; lần chạy LR 1e-4 đang dở được dừng và giữ nguyên thư mục.")
table("Cấu hình và kết quả lần huấn luyện Qwen LR 5e-5",
      ["Thuộc tính", "Giá trị"],
      [["Phương pháp", "QLoRA NF4, double quant, bf16; LoRA r=16, α=32, dropout 0.05, all-linear"],
       ["Learning rate / epoch", f"{cfg.get('learning_rate')} / {cfg.get('epochs')}, cosine, warmup 3%"],
       ["Batch hiệu dụng", f"{cfg.get('effective_batch_size')} (1 × 16 tích lũy)"],
       ["Mẫu dùng thực tế", f"train {cfg.get('train_rows')}, eval {cfg.get('eval_rows')} "
                            f"(loại {cfg['train_length_profile']['dropped_overlong']} mẫu > 8192 token)"],
       ["Token/epoch", f"{cfg.get('train_tokens_per_epoch'):,}".replace(",", " ")],
       ["Loss", "chỉ tính trên phần trả lời của assistant (completion-only)"],
       ["Số step", str(TRAIN["results"]["global_step"])],
       ["eval_loss cuối", f"{TRAIN['results']['final_metrics']['eval_loss']:.4f}"]],
      [4.5, 11.5], size=10)
ev = [[e["step"], f"{e['epoch']:.2f}", f"{e['eval_loss']:.4f}", f"{e['eval_mean_token_accuracy'] * 100:.2f}"]
      for e in TRAIN["results"]["eval_log"]]
table("eval_loss theo step", ["Step", "Epoch", "eval_loss", "Token accuracy (%)"], ev, [3, 3, 4, 4])
figure(DATA / "qwen-lr5e-05-training_curves.png",
       "Đường cong huấn luyện Qwen LR 5e-5 (loss, learning rate, gradient norm, token accuracy)")
p("eval_loss giảm từ 0,265 (step 25) xuống 0,250 (step 76) và gần như đi ngang ở epoch thứ hai, không có dấu "
  "hiệu overfit. Hai epoch có vẻ là vừa đủ cho LR này; cần so thêm với LR 1e-4 và 2e-4 trước khi kết luận. "
  "Cần nhớ eval_loss chỉ đo mức mô hình tái tạo câu trả lời của teacher; chất lượng sinh test thật chỉ được đo "
  "bằng nhánh Qwen-ft trong thực nghiệm CH2.")

# ================= 8. Sự cố =================
heading("8. SỰ CỐ KỸ THUẬT VÀ CÁCH XỬ LÝ", 1)
table("Sự cố trong đợt chạy",
      ["Sự cố", "Ảnh hưởng", "Xử lý"],
      [["Luồng b của nhánh tham chiếu treo ở p00106 từ 12:20 (không ghi file hơn 2 giờ)",
        "chậm ~2 giờ", "dừng process của mình, giữ thư mục treo ở ch2-v1-hung-runs, chạy lại từ p00106"],
       ["p00106 dừng ở degraded_official_samples (cả hai nhánh)", "đề bị loại khỏi so sánh",
        "lỗi phía pipeline với đề này; cần điều tra riêng"],
       ["p00257 nhánh base: oracle_status = not_requested", "TNR/TPR của đề này không tính cho base",
        "cần điều tra vì sao bước oracle không chạy"],
       ["Build llama.cpp CUDA lỗi (nvcc 11.5 + gcc 11)", "chậm ~30 phút",
        "dùng bản sao header đã vá, chỉ áp cho nvcc; không sửa file hệ thống"],
       ["Bản build sẵn chính thức cần glibc 2.38", "không dùng được", "build từ source"],
       ["Venv huấn luyện bị đổi thư viện khi cài converter", "không ảnh hưởng kết quả",
        "khôi phục đúng phiên bản từ pip-freeze.txt; lần sau dùng venv riêng"],
       ["Cổng 8080 trên A6000 do người khác dùng", "—", "serve ở 8091, tunnel về 8080 trên KHOI"],
       ["GPU dùng chung với process khác", "thời gian chạy local tăng", "ghi nhận, không can thiệp"]],
      [5.6, 3.6, 6.8], size=9.5)

# ================= 9. Giới hạn =================
heading("9. GIỚI HẠN VÀ HIỆU LỰC", 1)
bullet("9 đề so sánh được là mẫu nhỏ; khoảng tin cậy rộng và có thể đổi khi chạy đủ 50 đề.", "Cỡ mẫu. ")
bullet("Ở temperature 0, lần lặp chỉ đo được độ bất định của backend; đợt đầy đủ sẽ chạy 3 lần lặp.",
       "Một lần lặp. ")
bullet("Nhánh tham chiếu chạy trên cloud với mô hình lớn hơn 4 lần; nó là mốc trên, không phải so sánh cùng "
       "phần cứng.", "Mốc tham chiếu. ")
bullet("Expected output được tin khi các lời giải tham chiếu đồng thuận, nhưng đồng thuận chưa phải chứng minh "
       "đúng; điều này ảnh hưởng tới TPR.", "Oracle đồng thuận. ")
bullet("Khi mô hình sinh test thay đổi, prompt gửi phía code cũng thay đổi (prompt_changed), nhưng phía code "
       "được replay nên vẫn giống hệt giữa các nhánh.", "Prompt phía code. ")
bullet("Thời gian đo trên GPU dùng chung nên chưa phản ánh hiệu năng thật.", "Đo thời gian. ")
bullet("Nhánh base dùng llama.cpp build từ source với một header đã vá cho nvcc; nhánh ft sẽ dùng đúng bản build "
       "và cùng quy trình export để bảo đảm chỉ khác nhau ở adapter.", "Backend. ")

# ================= 10. Kế hoạch =================
heading("10. KẾ HOẠCH TIẾP THEO", 1)
restart_numbering()
numbered("Export adapter Qwen LR 5e-5 sang GGUF Q8_0 bằng cùng script và cùng bản llama.cpp, chạy nhánh "
         "local-qwen2.5-coder-7b-ft trên đúng 10 đề này để có phép so sánh base – ft đầu tiên.")
numbered("Chạy tiếp ma trận huấn luyện (Qwen LR 1e-4, 2e-4; Gemma 4 E4B; Seed-Coder-8B), chọn LR theo eval_loss.")
numbered("Mở rộng lên đủ 50 đề cohort và 3 lần lặp cho các nhánh local (cần duyệt vì tốn thời gian).")
numbered("Điều tra p00106 (degraded_official_samples), p00257 (oracle not_requested) và nguyên nhân treo.")
numbered("Bổ sung offline eval trên tập test 169 mẫu (tỷ lệ JSON hợp lệ, tỷ lệ case được chứng nhận) để phát hiện "
         "sớm mô hình tinh chỉnh bị hỏng định dạng.")

# ================= Phụ lục =================
heading("PHỤ LỤC A. TÁI LẬP KẾT QUẢ", 1)
p("Nhánh tham chiếu (ghi frozen set), trên KHOI:", indent=False)
code("python scripts/experiment_testgen_models.py run --name ch2-v1 \\\n"
     "  --arms config/experiment/ref-gemma4-31b-cloud.json --oracle \\\n"
     "  --problems p00242 p02768 p02685 p02781 p00231 p02548 p00106 p00254 p00040 p00257")
p("Serve mô hình base trên A6000 và mở tunnel:", indent=False)
code("python finetune/scripts/export_gguf.py --model-id Qwen/Qwen2.5-Coder-7B-Instruct \\\n"
     "  --llama-cpp ../llama.cpp --out finetune/gguf/qwen2.5-coder-7b-base-q8_0.gguf\n"
     "llama-server -m finetune/gguf/qwen2.5-coder-7b-base-q8_0.gguf --alias local-qwen2.5-coder-7b-base \\\n"
     "  --jinja -c 16384 -ngl 99 --parallel 1 --host 127.0.0.1 --port 8091\n"
     "ssh -N -R 127.0.0.1:8080:127.0.0.1:8091 KHOI@<tailscale-ip>")
p("Nhánh baseline và tổng hợp, trên KHOI:", indent=False)
code("python scripts/experiment_testgen_models.py run --name ch2-v1 \\\n"
     "  --arms config/experiment/local-qwen2.5-coder-7b-base.json --oracle --problems <10 đề như trên>\n"
     "python scripts/experiment_testgen_models.py summarize --name ch2-v1 \\\n"
     "  --baseline-arm local-qwen2.5-coder-7b-base --k 5 10 18")
p("Dữ liệu gốc của báo cáo nằm trong reports/ch2/data/ (rows.csv, summary.json, summary.md, báo cáo huấn luyện "
  "và thông tin export GGUF). Chạy lại build_ch2_preliminary.py để dựng lại tài liệu.", indent=False)

doc.save(OUT)
print(OUT)
