import io
from html import escape

from reportlab.lib.colors import HexColor
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer


def sections(report):
    yield "Executive summary", report["summary"]
    yield "Findings and evidence", [
        f'{item["statement"]} [{item["source_id"]}] — “{item["quote"]}”' for item in report["findings"]
    ]
    yield "Derived calculations", [
        item["description"] + " [" + ", ".join(item["source_ids"]) + "]"
        for item in report.get("calculations", [])
    ]
    yield "Conclusions and inference", report["conclusions"]
    yield "Limitations", report["limitations"] + report.get("gaps", []) + [
        "Model-based verification can miss errors. Inspect citations before relying on a finding.",
    ]
    yield "Comparisons to investigate", report.get("comparisons", [])
    yield "Contradictions and unsupported claims", [
        f'{item["statement"]} — {item["result"]}: {item["reason"]}' for item in report["excluded"]
    ]
    yield "Retrieval failures", [
        f'{item["target"]} — {item["reason"]}' for item in report["retrieval_failures"]
    ]
    yield "References", [
        f'[{item["id"]}] {item["title"]} — {item["url"]}' for item in report["references"]
    ]


def markdown(report):
    def safe(text):
        import re
        return re.sub(r'([\\`*_{}\[\]()#+.!|<>~])', r'\\\1', " ".join(text.splitlines()))

    lines = ["# " + safe(report["title"]), ""]
    if report["fixture"]:
        lines.extend(["**Offline synthetic fixture**", ""])
    for title, items in sections(report):
        lines.extend(["## " + title, ""])
        lines.extend("- " + safe(item) for item in items)
        lines.append("")
    return "\n".join(lines)


def pdf(report):
    output = io.BytesIO()
    styles = getSampleStyleSheet()
    styles["Title"].textColor = HexColor("#54445f")
    story = [Paragraph("AXIOM RESEARCH", styles["Heading3"]),
             Paragraph(escape(report["title"]), styles["Title"])]
    if report["fixture"]:
        story.append(Paragraph("Offline synthetic fixture", styles["Normal"]))
    for title, items in sections(report):
        if items:
            story.append(Paragraph(escape(title), styles["Heading2"]))
            for item in items:
                story.extend([Paragraph(escape(item), styles["BodyText"]), Spacer(1, 5)])
    SimpleDocTemplate(output, title=report["title"]).build(story)
    return output.getvalue()


def evaluate(report, trace, status):
    ids = {source["id"]: source["excerpt"] for source in report["references"]}
    findings = report["findings"]
    matched = sum(bool(claim["quote"]) and claim["quote"] in ids.get(claim["source_id"], "")
                  for claim in findings)
    unsupported = sum(item["result"] == "unsupported" for item in report["excluded"])
    contradictions = sum(item["result"] == "contradicted" for item in report["excluded"])
    start = next((row["created_at"] for row in trace if row["kind"] == "workflow"), None)
    finish = next((row["created_at"] for row in reversed(trace)
                   if row["kind"] == "workflow" and row["data"]["status"] == "completed"), None)
    return {
        "method": "deterministic", "fixture": report["fixture"],
        "citation_validity": {"valid": matched, "total": len(findings)},
        "evidence_coverage": {"cited_sources": len({item["source_id"] for item in findings}), "sources": len(ids)},
        "excluded_unsupported": unsupported, "excluded_contradictions": contradictions,
        "completed": status == "completed", "findings_present": bool(findings),
        "workflow_failures": sum(row["kind"] == "agent_failed" for row in trace),
        "tools_succeeded": sum(row["kind"] == "tool_completed" for row in trace),
        "tools_failed": sum(row["kind"] == "tool_failed" for row in trace),
        "agent_seconds": [{"agent": row["data"]["agent"], "seconds": row["data"]["duration"]}
                          for row in trace if row["kind"] in {"agent_completed", "agent_failed"}],
        "workflow_seconds": round((finish - start).total_seconds(), 3) if start and finish else None,
        "populated_sections": [title for title, items in sections(report) if items],
    }

