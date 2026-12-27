"""Local project reports. Workbook values are literal text; slides are static and offline."""
from html import escape
from io import BytesIO
import json
import re
import textwrap

from .project_index import HEADERS, KINDS
from .case_record import LIMITATIONS


def workbook_bytes(sections, rows, quotes, sanitize):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    book = Workbook()
    book.remove(book.active)

    def sheet(name, columns, widths, body):
        page = book.create_sheet(name)
        page.freeze_panes = "B2"
        page.sheet_view.showGridLines = False
        page.sheet_properties.pageSetUpPr.fitToPage = True
        page.page_setup.orientation = "landscape"
        page.page_setup.fitToWidth = 1
        page.page_setup.fitToHeight = 0
        for j, width in enumerate(widths, 1):
            page.column_dimensions[get_column_letter(j)].width = width
        for i, values in enumerate([columns, *body], 1):
            height = 28
            for j, value in enumerate(values, 1):
                text = sanitize(value if value is not None else "")
                if len(text) > 32767:
                    raise ValueError("表格单元格超长，请减少引用或改用 Word")
                cell = page.cell(i, j)
                cell.value = text
                cell.data_type = "s"
                cell.alignment = Alignment(vertical="center", wrap_text=True)
                cell.font = Font(name="Microsoft YaHei", size=10, bold=i == 1,
                                 color="FFFFFF" if i == 1 else "1B3449")
                cell.fill = PatternFill("solid", fgColor="106A70" if i == 1 else
                                        ("EDF5F6" if i % 2 == 0 else "FFFFFF"))
                lines = sum(1 + len(s) * 2 // widths[j-1] for s in text.splitlines())
                height = max(height, min(360, 17 * lines + 8))
            page.row_dimensions[i].height = height
        page.auto_filter.ref = page.dimensions
        page.print_title_rows = "1:1"

    sheet("项目概览", ["栏目", "内容"], [28, 100],
          [(t, text) for t, lines in sections if t != "项目资料与证据索引" for text in lines])
    sheet("证据索引", HEADERS, [27, 17, 44, 32, 34, 60, 70, 70, 30, 22, 54],
          [row.fields() for row in rows])
    sheet("选定引文", ["关联编号", "文献编号", "批次", "物理页码", "定位状态", "上游核验", "原文", "来源 SHA256"],
          [30, 34, 30, 16, 38, 14, 72, 70],
          [(quote_refs(q, rows), q.document_id, q.batch_id, page_range(q), q.location_status,
            str(q.upstream_verified), q.quote, q.source_content_sha256) for q in quotes])
    stream = BytesIO()
    book.save(stream)
    return stream.getvalue()


def quote_refs(q, rows):
    # A copy of a PDF in a different batch is not the provenance of this quotation.
    manifest = q.batch_manifest_sha256
    batches = [r.item.ref for r in rows if r.item.kind == "batch" and manifest
               and r.item.origin_id == q.batch_id and r.item.manifest == manifest]
    if not batches:
        return "未匹配"
    papers = [r.item.ref for r in rows if r.item.kind == "paper" and q.source_content_sha256
              and r.item.manifest == manifest and r.item.origin_id == q.document_id
              and r.item.digest == q.source_content_sha256]
    return ", ".join([*papers, *batches])


def page_range(q):
    return f"{q.page_start}–{q.page_end}" if q.page_start and q.page_end else "未提供"


def meeting_bytes(context, version, rows, quotes, sanitize, handoff):
    slides = []

    def add(title, values):
        chunks = []
        for value in values:
            for paragraph in sanitize(value).splitlines():
                if re.fullmatch(r".{0,20}SHA256 +[0-9a-f]{64}", paragraph):
                    chunks.append(paragraph)
                else:
                    chunks.extend(textwrap.wrap(paragraph, 42, replace_whitespace=False))
        for n in range(0, len(chunks), 7):
            slides.append((title + (" · 续" if n else ""), chunks[n:n+7]))

    add("项目简报", [context.topic or "未填写研究主题", "案例  " + (context.case_id or "未编号"),
                    "材料  " + (context.material or "未选择"), f"{len(rows)} 条索引记录  /  {len(quotes)} 条已选引文",
                    "BioResearch Workbench  " + version])
    add("交接核对", handoff)
    add("人工记录与进展", ["用户填写，尚需核验", context.findings or "尚未填写研究发现",
                          context.notes or "尚未填写研究备注"])
    seq_source = context.sources.get("sequence")
    if seq_source is not None:
        seq_data = json.loads(seq_source.snapshot_json)
        v3 = seq_data.get("bio_v3")
        if isinstance(v3, dict):
            v3_lines = [f"抗体对象  {seq_source.identifier}"]
            if v3.get("vh_segmented"):
                vh_l = v3.get("vh_cdr_lengths") or {}
                v3_lines.append(f"VH ({v3.get('vh_chain_type', 'VH')}) IMGT CDR 长度: {vh_l.get('CDR1', '-')}/{vh_l.get('CDR2', '-')}/{vh_l.get('CDR3', '-')} aa")
            if v3.get("paired") and v3.get("vl_segmented"):
                vl_l = v3.get("vl_cdr_lengths") or {}
                v3_lines.append(f"VL ({v3.get('vl_chain_type', 'VL')}) IMGT CDR 长度: {vl_l.get('CDR1', '-')}/{vl_l.get('CDR2', '-')}/{vl_l.get('CDR3', '-')} aa")
            if v3.get("biophysics_summary"):
                v3_lines.extend(str(v3["biophysics_summary"]).splitlines())
            high_hits = [h for h in v3.get("liabilities", []) if h.get("severity") in ("高", "中")]
            v3_lines.append(f"v3 检出扩展风险 {len(v3.get('liabilities', []))} 项（中高危 {len(high_hits)} 项）")
            add("抗体生信 v3 分析", v3_lines)
    for kind, title in (("bio", "BioLab 成果"), ("paper", "批次文献"), ("pdf", "本地参考资料"),
                        ("batch", "文献批次"), ("sequence", "分析记录")):
        subset = [r for r in rows if r.item.kind == kind]
        if subset:
            add(title, [f"[{r.item.ref}] {r.item.title} · {r.status}" for r in subset])
    for q in quotes:
        add("选定引文", [quote_refs(q, rows), f"{q.document_id} · PDF 物理页码 {page_range(q)}",
                       q.location_status + " · 未独立核验原始 PDF", q.quote])
    add("后续事项", ["人工记录", context.recommendations or "尚未填写",
                     "历史记录在重新核验前不能作为当前结果。"])
    add("局限与说明", [*LIMITATIONS, *[v for v in context.scientific_limitations or () if v not in LIMITATIONS]])
    for r in rows:
        e = r.item
        add("证据附录", [e.ref + " · " + KINDS[e.kind], e.title, r.status, *(c.detail() for c in r.checks),
                         e.origin_id, e.locator, "来源 SHA256  " + e.digest,
                         ("清单 SHA256  " + e.manifest) if e.manifest else "", e.doi])
    html = ['''<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline'">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>项目组会简报</title>
<style>
*{box-sizing:border-box}html{scroll-snap-type:y mandatory}body{margin:0;background:#102a43;color:#16354b;font-family:"Microsoft YaHei",sans-serif}
section{height:100vh;padding:6vh 8vw;background:#f5f9fb;scroll-snap-align:start;position:relative;border-top:1vh solid #0d8580}
section:first-child{background:#102a43;color:white}header{letter-spacing:.15em;color:#1ba99e;font-weight:bold;font-size:min(2vh,2vw)}
h1{font-size:min(5.3vh,5vw);margin:4vh 0}p{font-size:min(3.4vh,1.93vw);margin:0 0 1.2vh;overflow-wrap:anywhere;line-height:1.38}
footer{position:absolute;bottom:4vh;left:8vw;right:8vw;display:flex;justify-content:space-between;color:#138780}
a{color:inherit;text-decoration:none;margin-left:2vw}
@page{size:320mm 180mm;margin:0}@media print{section{height:179mm;break-after:page;print-color-adjust:exact}section:first-child{color:#16354b;background:white}a{display:none}}
</style><body>''']
    for i, (title, lines) in enumerate(slides, 1):
        html.append(f'<section id="s{i}"><header>BIORESEARCH  /  组会报告</header><h1>{escape(title)}</h1>')
        html.extend("<p>" + escape(text) + "</p>" for text in lines)
        html.append(f'<footer><span>{i:02} / {len(slides):02}</span><nav><a href="#s1">首页</a>'
                    f'<a href="#s{max(1,i-1)}">上一页</a><a href="#s{min(len(slides),i+1)}">下一页</a></nav></footer></section>')
    return ("".join(html) + "</body></html>").encode("utf8")
