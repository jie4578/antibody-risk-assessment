"""Local report projections from current verified snapshots and explicit user selections."""
from io import BytesIO
import json
import re

from .case_context import SOURCE_LABELS
from .case_record import LIMITATIONS, atomic_write, utc_now


def plain(value):
    """Inert text for both report formats, with Markdown metacharacters escaped."""
    text = str(value)
    # Suppress automatic external-resource links and raw HTML.
    text = re.sub(r"([\\\\\x60*{}\[\]()<>!#|])", r"\\\1", text).replace("\r", "")
    # CommonMark treats single intraword underscores as literal text.
    return re.sub(r"(?<![A-Za-z0-9])_|_(?![A-Za-z0-9])", r"\\_", text)


def _check_quote_sources(context, quotes):
    if not quotes:
        return
    active = context.sources.get("literature")
    if active:
        documents = json.loads(active.snapshot_json).get("documents", [])
        ids = {(doc["document_id"], doc["source_content_sha256"]) for doc in documents}
        if all(q.batch_id == active.identifier and q.batch_manifest_sha256 == active.sha256
               and (q.document_id, q.source_content_sha256) in ids for q in quotes):
            return
    raise ValueError("所选引文与当前文献批次不一致。请重新接入批次后勾选引文。")


def report_sections(context, version, quotes=(), *, revision=None):
    _check_quote_sources(context, quotes)
    from .project_index import traces, describe
    from .project_reports import quote_refs
    rows = traces(context)
    checked = [r for r in rows if r.checks]
    issues = [r for r in checked if any(not check.matched for check in r.checks)]
    handoff = [revision or "草稿 · 未核对已保存的案例文件"]
    if rows:
        handoff.append(f"索引 {len(rows)} 条 · 本次核对原件 {len(checked)} 条 · "
                       f"其中异常 {len(issues)} 条 · 共待复核 {sum(r.pending for r in rows)} 条")
        if issues:
            handoff.append("异常编号  " + "、".join(r.item.ref for r in issues[:5])
                           + (" 等，详见证据索引。" if len(issues) > 5 else ""))
    handoff.append("案例文件指纹仅用于核对文件版本。来源核对状态和勾选的引文以本次导出为准，重开后需重新核对。")
    sections = [("案例基本信息", [
        f"案例编号  {context.case_id}", f"研究主题  {context.topic}", f"材料类型  {context.material}",
        f"导出 UTC  {utc_now()}", f"应用版本  {version}",
        "本报告区分当前核验结果、历史记录及用户研究判断。",
    ]), ("交接核对", handoff)]
    for kind, title in SOURCE_LABELS.items():
        current = context.sources.get(kind)
        lines = [f"当前来源核验  {context.source_status(kind)}"]
        if current is None:
            lines.append("当前可信快照缺失；仅有历史记录时不据此补写科研结果。")
        else:
            lines.extend([f"来源身份  {current.identifier}", f"来源 SHA256  {current.sha256}",
                          f"当前摘要  {current.summary}"])
            data = json.loads(current.snapshot_json)
            if kind == "sequence":
                for key, label in (("rule_version", "规则版本"), ("score", "规则评分"),
                                   ("risk_level", "规则风险等级"), ("sequence_length", "序列长度")):
                    lines.append(f"{label}  {data.get(key, '未提供')}")
                for item in data.get("risks", []):
                    lines.append(f"风险位点  {item['position']} · {item['motif']} · {item['category']} · {item['region']}")
                v3 = data.get("bio_v3")
                if isinstance(v3, dict):
                    lines.append("抗体生信分析 v3（IMGT 保守锚点切分 + 理化面板 + 双链扩展风险）")
                    if v3.get("vh_segmented"):
                        vh_lens = v3.get("vh_cdr_lengths") or {}
                        lines.append(
                            f"VH 切分（{v3.get('vh_chain_type', 'VH')}）  "
                            f"CDR1={vh_lens.get('CDR1', '-')} aa · CDR2={vh_lens.get('CDR2', '-')} aa · CDR3={vh_lens.get('CDR3', '-')} aa"
                        )
                    else:
                        lines.append(f"VH 切分（{v3.get('vh_chain_type', '未识别')}）  未匹配标准 IMGT 锚点")
                    if v3.get("paired"):
                        if v3.get("vl_segmented"):
                            vl_lens = v3.get("vl_cdr_lengths") or {}
                            lines.append(
                                f"VL 切分（{v3.get('vl_chain_type', 'VL')}）  "
                                f"CDR1={vl_lens.get('CDR1', '-')} aa · CDR2={vl_lens.get('CDR2', '-')} aa · CDR3={vl_lens.get('CDR3', '-')} aa"
                            )
                        else:
                            lines.append(f"VL 切分（{v3.get('vl_chain_type', '未识别')}）  未匹配标准 IMGT 锚点")
                    if v3.get("biophysics_summary"):
                        lines.extend(str(v3["biophysics_summary"]).splitlines())
                    for item in v3.get("liabilities", []):
                        lines.append(
                            f"v3 扩展风险  [{item['chain']}] {item['position']} · {item['motif']} · "
                            f"{item['category']} · {item['region']} · 严重度 {item['severity']}"
                        )
                lines.append("规则扫描与理化计算属于计算预测，不能代替化学稳定性和可开发性实验验证。")
            else:
                for key, label in (("state", "接入状态"), ("source_state", "上游任务状态"), ("experiment", "分析类型")):
                    lines.append(label + "  " + str(data.get(key, "未提供")))
                if kind == "biolab":
                    metrics = data.get("elisa")
                    if metrics is None:
                        lines.append("ELISA 4PL 指标未提供；保留该报告类型实际已有的摘要。")
                    else:
                        lines.extend(key + "  " + json.dumps(value, ensure_ascii=False)
                                     for key, value in metrics.items())
                else:
                    lines.append("文献数量  " + str(data.get("counts", {}).get("document_count", "未提供")))
                    for key, label in (("records", "原始提取记录数"), ("groups", "引文位置组数"),
                                       ("unresolved", "未归组记录数")):
                        lines.append(label + "  " + str(data.get("citation_counts", {}).get(key, "未提供")))
                lines.extend(["QC", *data.get("warnings", []), "上游限制", *data.get("limitations", [])])
                for item in data.get("artifacts", []):
                    lines.append(f"产物  {item['role']} · {item['name']} · {item['hash_status']}")
                    lines.append("产物 SHA256  " + str(item["observed_sha256"] or "未取得"))
            if kind == "literature":
                lines.append("用户明确选择的引文及 PDF 物理页码")
                if not quotes:
                    lines.append("本次未选择引文。")
                for quote in quotes:
                    lines.extend([f"文献  {quote.document_id}；批次  {quote.batch_id}",
                                  f"来源摘要  {quote.source_content_sha256}",
                                  f"PDF 物理页码  {quote.page_start}–{quote.page_end}",
                                  f"定位状态  {quote.location_status}；上游 verified  {quote.upstream_verified}",
                                  quote.quote])
                lines.append("原始 PDF 未独立核验。引文组数不代表独立实验或证据强度。")
        previous = context.historical_sources.get(kind)
        if previous:
            lines.extend(["历史记录（用户可编辑，尚需当前核验）",
                          f"历史来源身份  {previous.identifier}", f"历史来源 SHA256  {previous.sha256}"])
            historical_limits = json.loads(previous.snapshot_json).get("limitations", [])
            if historical_limits:
                lines.extend(["历史来源限制（用户可编辑历史记录，未据此核验当前来源）", *historical_limits])
        sections.append((title, lines))
    current = context.association
    historical = context.historical_association
    lines = ["当前人工关联  " + (current.kind if current else "未关联")]
    if current:
        lines.extend(["当前依据  " + current.basis, "当前关系由用户声明，系统未验证同一分子或实验样品。"])
    lines.append("历史人工关联  " + (historical.kind if historical else "未保存历史关联"))
    if historical:
        lines.append("历史依据  " + historical.basis)
        lines.extend(f"历史关联成员  {kind} · {source.identifier} · {source.sha256}"
                     for kind, source in historical.sources)
    lines.extend(["用户研究发现", context.findings or "未填写", "研究备注", context.notes or "未填写",
                  "后续实验建议（用户研究判断）", context.recommendations or "未填写"])
    sections.append(("人工关联与研究判断", lines))
    sections.append(("局限性与来源记录", list(LIMITATIONS)))
    declared = [item for item in (context.scientific_limitations or ()) if item not in LIMITATIONS]
    if declared:
        sections.append(("案例文件科学限制记录", [
            "以下为用户可编辑的研究记录，未经系统独立核验。",
            *declared,
        ]))
    if rows:
        index = ["编号仅用于定位材料。指纹匹配不证明内容真实，题名和笔记可由用户修改。"]
        index.extend(describe(row) for row in rows)
        for quote in quotes:
            index.append(f"引文对应  {quote.document_id} · {quote_refs(quote, rows)}")
        sections.append(("项目资料与证据索引", index))
    return [(title, [without_paths(value) for value in values]) for title, values in sections]


# Do not repeat incidental absolute paths carried in upstream messages or notes.
def without_paths(value):
    return re.sub(r"(?<![A-Za-z0-9:/])(?:(?:[A-Za-z]:[\\/]|\\\\)[^\s<>\x22]+|/(?:[^/\s<>\x22]+/)+[^\s<>\x22]+)",
                  "[本地路径已省略]", str(value))

def markdown_bytes(sections):
    lines = ["# 综合科研案例报告", ""]
    for title, paragraphs in sections:
        lines.extend(["## " + plain(title), ""])
        for paragraph in paragraphs:
            # Escaping also applies to user notes and selected upstream quotations.
            text = plain(paragraph).replace("://", "\\://")
            lines.extend([text, ""])
    return ("\n".join(lines)).encode("utf8")


def docx_bytes(sections):
    try:
        from docx import Document
        from docx.shared import Inches, Pt, RGBColor
        from docx.oxml.ns import qn
    except ImportError as exc:
        raise RuntimeError("DOCX_DEPENDENCY_UNAVAILABLE") from exc
    document = Document()
    document.sections[0].page_width = Inches(8.5)
    document.sections[0].page_height = Inches(11)
    style = document.styles["Normal"]
    style.font.name = "Microsoft YaHei"
    style.font.size = Pt(11)
    style.element.rPr.rFonts.set(qn("w:eastAsia"), "Microsoft YaHei")
    header = document.sections[0].header.paragraphs[0]
    header.add_run("BIORESEARCH    /    项目档案").font.color.rgb = RGBColor(12, 111, 112)
    footer = document.sections[0].footer.paragraphs[0]
    footer.add_run("研究记录  ·  请核对来源与局限     /     ")
    from docx.oxml import OxmlElement
    page = OxmlElement("w:fldSimple")
    page.set(qn("w:instr"), "PAGE")
    footer._p.append(page)
    for name in ("Title", "Heading 1"):
        heading = document.styles[name]
        heading.font.color.rgb = RGBColor(0, 0, 0)
        for border in heading.element.findall(".//" + qn("w:pBdr")):
            border.getparent().remove(border)
    document.add_paragraph("综合科研案例报告", style="Title")
    for title, paragraphs in sections:
        heading = document.add_heading(title, level=1)
        if title == "项目资料与证据索引":
            heading.paragraph_format.page_break_before = True
        for paragraph in paragraphs:
            item = document.add_paragraph(str(paragraph))
            if title == "项目资料与证据索引" and str(paragraph).startswith("证据编号"):
                item.paragraph_format.space_before = Pt(10)
                item.runs[0].font.size = Pt(10)
                item.runs[0].font.color.rgb = RGBColor(12, 81, 91)
    stream = BytesIO()
    document.save(stream)
    return stream.getvalue()


def export_report(path, kind, context, version, quotes=(), *, overwrite=False, revision=None):
    sections = report_sections(context, version, quotes, revision=revision)
    if kind == "md":
        content = markdown_bytes(sections)
    elif kind == "docx":
        content = docx_bytes(sections)
    elif kind in {"html", "xlsx"}:
        from .project_index import traces
        from .project_reports import workbook_bytes, meeting_bytes
        rows = traces(context)
        content = (workbook_bytes(sections, rows, quotes, without_paths) if kind == "xlsx"
                   else meeting_bytes(context, version, rows, quotes, without_paths, dict(sections)["交接核对"]))
    else:
        raise ValueError("UNSUPPORTED_REPORT_FORMAT")
    atomic_write(path, content, overwrite=overwrite)
