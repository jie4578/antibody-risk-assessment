"""Compare a user-selected copy with one registered entry. No paths are retained."""
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from .adapters import inspect_biolab, inspect_literature_evidence
from .common import IntegrationError
from .project_index import biolab_entry, local_pdf, paper_entries


@dataclass(frozen=True)
class SourceCheck:
    scope: str
    outcome: str
    reason: str
    observed: str
    when: str

    @property
    def matched(self):
        return self.outcome == "match"

    @property
    def status(self):
        return self.scope + " " + {"match": "一致", "different": "不一致", "unavailable": "读取失败",
                                  "incomplete": "待复核"}[self.outcome]

    def detail(self):
        lines = [f"{self.when} · {self.status}", self.reason]
        if self.observed:
            lines.append("所选文件 SHA256  " + self.observed)
        return "\n".join(lines)


def compare_original(entry, selected):
    """The only inputs are the immutable registration and explicit file choice."""
    path = Path(selected)
    pdf = entry.kind == "pdf" or (entry.kind == "paper" and path.suffix.lower() == ".pdf")
    scope = "PDF" if pdf else "成果清单" if entry.kind == "bio" else "批次清单"

    def result(outcome, reason, observed=""):
        when = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")
        return SourceCheck(scope, outcome, reason, observed, when)

    try:
        if pdf:
            digest = local_pdf(path).digest
            if digest != entry.digest:
                return result("different", "与登记的来源 SHA256 不同。请检查文件版本。", digest)
            return result("match", "文件字节与登记指纹一致。未检查引文、页码或内容真实性。", digest)

        if entry.kind == "bio":
            summary = inspect_biolab(path)
        elif entry.kind == "paper":
            summary = inspect_literature_evidence(path)
        else:
            raise ValueError("Unsupported entry")
        digest = summary.manifest_sha256
        if digest != entry.manifest:
            return result("different", "清单 SHA256 不同。请核对批次和版本。", digest)
        if entry.kind == "bio":
            current = biolab_entry(summary)
        else:
            current = next((item for item in paper_entries(summary) if item.origin_id == entry.origin_id), None)
        if not current or current.digest != entry.digest or current.origin_id != entry.origin_id:
            return result("different", "清单相同，但登记的来源编号或文件指纹不符。", digest)
        if current.locator != entry.locator:
            return result("different", "清单相同，但产物状态或文献定位与登记内容不符。", digest)
        if summary.state != "COMPLETED_SOURCE_REPORTED":
            return result("incomplete", "清单相同，但上游结果不完整或有待处理的提示。", digest)
        if entry.kind == "bio":
            if any(a.hash_status != "CONTENT_HASH_MATCH" for a in summary.artifacts):
                return result("incomplete", "清单相同，部分产物没有可比对的声明指纹。", digest)
            return result("match", "清单和列出的产物指纹匹配。未判断结果是否有效。", digest)
        return result("match", "本条文献的清单、编号、来源指纹和登记定位一致。原始 PDF 需单独核对。", digest)
    except IntegrationError as exc:
        if exc.code in {"HASH_MISMATCH", "SOURCE_CHANGED"}:
            return result("different", "产物与清单声明不符，或文件在读取中发生变化。请核对整个目录。")
        return result("unavailable", f"清单或配套文件未通过检查（{exc.code}）。请确认目录完整、文件可读。")
    except (OSError, ValueError):
        return result("unavailable", "无法读取所选文件。请检查类型、大小、访问权限或文件是否已移走。")
