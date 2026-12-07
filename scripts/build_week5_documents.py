"""Build the Week 5 data model from saved schema and measurement evidence."""

import json
import math
from pathlib import Path

from docx import Document  # type: ignore[import-untyped]
from docx.oxml import OxmlElement  # type: ignore[import-untyped]
from docx.oxml.ns import qn  # type: ignore[import-untyped]
from docx.shared import Inches, Pt, RGBColor  # type: ignore[import-untyped]
from PIL import Image, ImageDraw, ImageFont

ROOT = Path("weekly/week-05")


def diagram(name, positions, edges, size):
    image = Image.new("RGB", size, "white")
    draw = ImageDraw.Draw(image)
    font_path = Path("C:/Windows/Fonts/times.ttf")
    font = (
        ImageFont.truetype(str(font_path), 38)
        if font_path.exists()
        else ImageFont.load_default(size=34)
    )
    width, height = 580, 115
    for parent, child in edges:
        x, y = positions[parent]
        xx, yy = positions[child]
        if y == yy:
            a = (x + width, y + height / 2)
            b = (xx, yy + height / 2)
        elif yy > y:
            a = (x + width / 2, y + height)
            b = (xx + width / 2, yy)
        else:
            a = (x + width / 2, y)
            b = (xx + width / 2, yy + height)
        if name == "history_er.png" and parent == "robots":
            a = (x + width, y + height / 2)
            b = (xx, yy + height / 2)
            draw.line([a, (700, a[1]), (700, b[1]), b], fill="#666666", width=3)
        else:
            draw.line([a, b], fill="#666666", width=3)
        angle = (
            0
            if name == "history_er.png" and parent == "robots"
            else math.atan2(b[1] - a[1], b[0] - a[0])
        )
        points = [
            b,
            (b[0] - 18 * math.cos(angle - 0.45), b[1] - 18 * math.sin(angle - 0.45)),
            (b[0] - 18 * math.cos(angle + 0.45), b[1] - 18 * math.sin(angle + 0.45)),
        ]
        draw.polygon(points, fill="#666666")
    for label, (x, y) in positions.items():
        draw.rectangle(
            (x, y, x + width, y + height), fill="white", outline="black", width=3
        )
        draw.text(
            (x + width / 2, y + height / 2), label, fill="black", font=font, anchor="mm"
        )
    path = ROOT / "results" / name
    image.save(path)
    return path


def table(doc, headers, rows, widths):
    result = doc.add_table(rows=1, cols=len(headers))
    result.autofit = False
    for col, width in zip(result.columns, widths):
        col.width = Inches(width)
    for i, value in enumerate(headers):
        result.rows[0].cells[i].text = value
    props = result.rows[0]._tr.get_or_add_trPr()
    props.append(OxmlElement("w:tblHeader"))
    for values in rows:
        cells = result.add_row().cells
        for i, value in enumerate(values):
            cells[i].text = str(value)
    for row_index, row in enumerate(result.rows):
        row._tr.get_or_add_trPr().append(OxmlElement("w:cantSplit"))
        for i, cell in enumerate(row.cells):
            cell.width = Inches(widths[i])
            pr = cell._tc.get_or_add_tcPr()
            borders = OxmlElement("w:tcBorders")
            for side in ("top", "left", "bottom", "right"):
                line = OxmlElement("w:" + side)
                for key, value in (("val", "single"), ("sz", "4"), ("color", "D9D9D9")):
                    line.set(qn("w:" + key), value)
                borders.append(line)
            pr.append(borders)
            if row_index == 0:
                shade = OxmlElement("w:shd")
                shade.set(qn("w:fill"), "E7E7E7")
                pr.append(shade)
            for p in cell.paragraphs:
                if headers[i].startswith(("Before", "After")):
                    p.alignment = 2
                p.paragraph_format.space_after = Pt(3)
                p.paragraph_format.space_before = Pt(3)
                p.paragraph_format.line_spacing = 1
                if row_index == 0:
                    p.paragraph_format.keep_with_next = True
                for run in p.runs:
                    run.font.name = "Times New Roman"
                    run.font.size = Pt(11)
                    run.bold = row_index == 0
    return result


def main():
    schema = json.loads((ROOT / "results/schema.json").read_text(encoding="utf-8"))
    plans = json.loads((ROOT / "results/query_plans.json").read_text(encoding="utf-8"))
    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Inches(8.5), Inches(11)
    section.top_margin = section.bottom_margin = section.left_margin = (
        section.right_margin
    ) = Inches(1)
    for style in doc.styles:
        if style.type == 1:
            style.font.name = "Times New Roman"
            style.font.color.rgb = RGBColor(0, 0, 0)
        for font in style.element.iter(qn("w:rFonts")):
            for attr in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"):
                font.attrib.pop(qn("w:" + attr), None)
        for border in list(style.element.iter(qn("w:pBdr"))):
            border.getparent().remove(border)
    normal = doc.styles["Normal"]
    normal.font.size = Pt(12)
    normal.paragraph_format.line_spacing = 1.1
    normal.paragraph_format.space_after = Pt(6)
    doc.styles["Title"].font.size = Pt(18)
    doc.styles["Heading 1"].font.size = Pt(15)
    doc.styles["Heading 2"].font.size = Pt(13)
    for name in ("Heading 1", "Heading 2"):
        doc.styles[name].paragraph_format.space_before = Pt(12)
        doc.styles[name].paragraph_format.space_after = Pt(6)
    footer = section.footer.paragraphs[0]
    footer.alignment = 2
    footer.add_run("FleetLink Week 5, page ")
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), "PAGE")
    footer._p.append(field)
    doc.core_properties.author = "Qiushi Chen"
    doc.add_heading("FleetLink Mission Data Model", 0)
    doc.add_paragraph("Week 5 implementation, Qiushi Chen")
    markdown = ["# FleetLink Mission Data Model", ""]

    def section_text(heading, paragraphs):
        doc.add_heading(heading, 1)
        markdown.extend(["## " + heading, ""])
        for p in paragraphs:
            doc.add_paragraph(p)
            markdown.extend([p, ""])

    section_text(
        "Schema and upgrade",
        [
            "Week 5 gives the simulated fleet persistent missions and history. PostgreSQL 16 stores the relational model; SQLAlchemy maps it, and Alembic owns every deployment schema change. The existing fleetlink_commands, fleetlink_leases and fleetlink_audit names remain stable so earlier command records retain their identity.",
            "Revision 001 captures the Week 4 command schema and audit trigger. It also adopts a compatible existing Week 4 database without deleting records. Revision 002 adds the fleet, mission, telemetry and policy tables, backfills robot identities from legacy records, and installs foreign keys. Revision 003 adds ordered command and audit history indexes. The migration test downgrades to the old schema, removes migration bookkeeping and proves that adoption preserves a real command.",
            "Run alembic upgrade head before starting the service. The first persistence operation can also run this same chain under a PostgreSQL advisory lock. No production schema is built with create_all. SQLite create_all remains only for isolated legacy unit tests. Take a database backup before an existing deployment upgrade.",
        ],
    )
    doc.add_heading("Entity relationships", 1)
    doc.add_paragraph(
        "Arrows below run from a parent to its children. The column reference lists every actual foreign key; the diagrams summarize the main relationships."
    )
    core = {
        "sites": (770, 35),
        "robots": (40, 300),
        "missions": (770, 300),
        "zones": (1500, 300),
        "assignments": (40, 850),
        "mission_steps": (770, 850),
        "waypoints": (1500, 600),
    }
    figure = diagram(
        "mission_er.png",
        core,
        [
            ("sites", "robots"),
            ("sites", "missions"),
            ("sites", "zones"),
            ("zones", "waypoints"),
            ("robots", "assignments"),
            ("missions", "assignments"),
            ("missions", "mission_steps"),
            ("waypoints", "mission_steps"),
        ],
        (2120, 1030),
    )
    doc.add_picture(str(figure), width=Inches(6.5))
    doc.add_paragraph("Mission structure and assignment relationships.")
    doc.add_heading("Control and history relationships", 2)
    controls = {
        "robots": (40, 395),
        "fleetlink_leases": (770, 35),
        "fleetlink_commands": (770, 200),
        "fleetlink_audit": (1500, 200),
        "telemetry_samples": (770, 365),
        "telemetry_rollups": (770, 530),
        "events": (770, 695),
        "robot_zone_grants": (770, 860),
    }
    figure = diagram(
        "history_er.png",
        controls,
        [
            ("robots", "fleetlink_leases"),
            ("robots", "fleetlink_commands"),
            ("fleetlink_commands", "fleetlink_audit"),
            ("robots", "telemetry_samples"),
            ("robots", "telemetry_rollups"),
            ("robots", "events"),
            ("robots", "robot_zone_grants"),
        ],
        (2120, 1060),
    )
    doc.add_picture(str(figure), width=Inches(6.5))
    doc.add_paragraph(
        "Assignments also parent command and lease assignment_id fields. Zones parent robot zone grants. Retention policies apply by the robot's platform."
    )
    markdown.extend(["## Entity relationships", "", "~~~mermaid", "erDiagram"])
    for item in schema:
        for col in item["columns"]:
            for target in col["foreign_keys"]:
                markdown.append(
                    f"    {target.split('.')[0]} ||--o{{ {item['name']} : {col['name']}"
                )
    markdown.extend(["~~~", ""])
    section_text(
        "Keys, references and concurrency",
        [
            "Robot, site, zone and waypoint IDs are readable strings of at most 64 characters. Missions, assignments, commands, steps, samples and events use UUID strings. Foreign keys reject orphan references. Waypoint coordinates and zone site membership are immutable through the API, so a running mission cannot silently change its route.",
            "A unique mission_id and step_order constraint preserves ordered steps. Partial unique indexes allow at most one ACTIVE or PAUSED assignment per robot and per mission. Manual assignment locks the robot resource and mission; the queue claims candidates individually with FOR UPDATE SKIP LOCKED. Two hundred rounds of eight independent assigners check exclusivity, and a separate competing-queue test checks work distribution.",
            "Manual mission edits use a version column and an atomic UPDATE with a matching version condition. A stale edit returns 409. Mission actions compare the version while holding the row lock. New list endpoints all use items and next_cursor, with timestamp plus ID ordering and signed cursors bound to filters. Existing live robot and legacy audit endpoints keep their earlier contracts.",
            "The command lease_id is a historical authority snapshot rather than a foreign key to the mutable lease identity. Assignment current_command_id is an application-checked pointer; the command's assignment_id supplies the relational foreign key without a circular dependency. Result application checks that the command is still the assignment's current command and records an application receipt.",
        ],
    )
    section_text(
        "Mission execution and recovery",
        [
            "Missions support ONESHOT and looping PATROL steps. Assignment requires a matching site, every zone grant, enough battery, commands-v1 and simulated-motion capabilities, and a non-OFFLINE observation received within 2.5 seconds. A stop-only Java client cannot receive a motion mission. The worker checks the queue each second and issues steps through the existing durable command path.",
            "An active assignment owns a short internal control lease, renewed while the robot remains eligible. State changes and lease mutations produce audit entries. Only a robot COMMAND_RESULT, or the equivalent robot-confirmed reconnect outcome, advances a step. Sending, acknowledging, reaching a server deadline or receiving telemetry never implies mission completion. Applying the same result twice leaves progress unchanged.",
            "Pause and cancel revoke mission control and cancel active delivery. Resume waits for a confirmed outcome before issuing a new command for an unfinished step. A completed step can still be recorded while paused. A cancelled command caused by an operator pause leaves the mission paused. Robot rejection, failure or expiry fails the assignment. A server timeout without a robot outcome pauses the mission for reconciliation.",
        ],
    )
    section_text(
        "Retention and location privacy",
        [
            "Rover raw telemetry and events are retained for seven days by default. One-minute position and battery aggregates are retained for ninety days. Fari overrides these defaults to one day of raw history and seven days of aggregates. Policies are configurable through the authenticated retention endpoint. Historical API reads enforce the current windows even when a physical cleanup run is delayed.",
            "The retention command defaults to dry-run. Apply mode aggregates eligible old samples and deletes expired raw rows, expired rollups and events in one transaction under an advisory lock. Repeated runs do not double-count samples. Cutoffs align to complete UTC minutes. A cron-invoked command or equivalent scheduled job must run regularly to reclaim storage; the runbook shows the invocation and logs.",
            "Rollups store sample counts, sums, and battery minimum and maximum. History calculates weighted means across stored rollups and remaining raw samples. Raw and ten-second history cover the raw retention window. One-minute history covers the longer window. Heading and categorical mode are not averaged. Expired replay data cannot recreate a location record after its allowed raw window.",
            "Fari's default event client sends no pose stream, and the seed generator creates no Fari pose samples. An explicitly configured Fari telemetry producer still receives the shorter location policy. Location means remain sensitive data. Mission waypoint configuration, command targets and immutable audit entries have separate purposes and are not purged by the telemetry job. Operator tokens are development credentials, and all authenticated operators currently share application access; production role and retention approval remains a deployment concern.",
        ],
    )
    table(
        doc,
        ["Platform", "Raw telemetry / events", "One-minute aggregates"],
        [("rover", "7 days", "90 days"), ("fari", "1 day", "7 days")],
        [1.4, 2.55, 2.55],
    )
    section_text(
        "Index evidence and storage choice",
        [
            "The fixed seed fixture spans fourteen days, thirty robots, three sites and three thousand historical missions. Rover sampling every sixty seconds keeps the fixture bounded at 544,320 telemetry rows; live simulator ingestion remains five samples per second by default. The seed CLI accepts an explicit end date and stable namespace for repeatability. All data is synthetic.",
            plans["method"],
            "A B-tree on robot_id, captured_at and sample_id supports per-robot ordered history. A BRIN index on captured_at supports broad time scans on the append-oriented telemetry table. This phase keeps one telemetry table instead of time partitions: the measured fixture is manageable with these indexes and avoids adding partition lifecycle operations before their need is measured. The step-order unique constraint also supplies its required composite index.",
            "BRIN summaries need maintenance after bulk loading. An initial unsummarized fixture required excessive heap rechecks. The seed and measurement scripts now call brin_summarize_new_values, and the result file retains the initial plan as well as maintained before/after plans. Normal table vacuuming also summarizes new ranges. Reference: PostgreSQL 16 BRIN introduction, https://www.postgresql.org/docs/16/brin-intro.html.",
            "The following are database execution times, not HTTP response latency or a production throughput guarantee. The complete plans, row counts and buffer statistics are saved in query_plans.json and the worked-query document. Small sub-millisecond differences are sensitive to caching and scheduling; indexes are not claimed to improve every possible query. Legacy robot-only indexes remain for compatibility with existing read paths; uniqueness indexes enforce correctness independently of speed.",
        ],
    )
    measurements = [
        (
            q["name"],
            f"{q['before']['Execution Time']:.3f}",
            f"{q['after']['Execution Time']:.3f}",
        )
        for q in plans["queries"]
    ]
    table(
        doc,
        ["Query pattern", "Before (ms)", "After (ms)"],
        measurements,
        [4.1, 1.2, 1.2],
    )
    markdown.extend(
        [
            "| Query | Before ms | After ms |",
            "| --- | ---: | ---: |",
            *[f"| {a} | {b} | {c} |" for a, b, c in measurements],
            "",
        ]
    )
    section_text(
        "Column reference",
        [
            "PK marks a primary-key component. FK identifies the referenced table and column. YES in Nullable permits SQL NULL. The reference is generated from the same SQLAlchemy metadata used by migrations."
        ],
    )
    for entity in schema:
        doc.add_heading(entity["name"], 2)
        rows = []
        markdown.extend(
            [
                "### " + entity["name"],
                "",
                "| Column | Type and references | Nullable |",
                "| --- | --- | --- |",
            ]
        )
        for c in entity["columns"]:
            detail = (
                c["type"]
                + ("; PK" if c["primary_key"] else "")
                + "".join("; FK " + fk for fk in c["foreign_keys"])
            )
            nullable = "YES" if c["nullable"] else "NO"
            rows.append((c["name"], detail, nullable))
            markdown.append(f"| {c['name']} | {detail} | {nullable} |")
        table(
            doc, ["Column", "Type and references", "Nullable"], rows, [2.05, 3.6, 0.85]
        )
        markdown.append("")
    section_text(
        "Operation and boundaries",
        [
            "Run one gateway worker so live routing and operator presence share one process. Database locks and assignment constraints work across independent database clients, while this phase does not distribute WebSocket routing across processes. History survives a gateway restart; current robot observations must be refreshed before further assignment.",
            "Verification includes real simulator completion and restart persistence.",
        ],
    )
    doc.save(ROOT / "W05_Data_Model.docx")
    (ROOT / "W05_Data_Model.md").write_text("\n".join(markdown), encoding="utf-8")
    tests = (ROOT / "results/pytest.txt").read_text(encoding="utf-8-sig")
    summary = next(line.strip() for line in tests.splitlines() if " passed in " in line)
    acceptance = json.loads(
        (ROOT / "results/mission_acceptance.json").read_text(encoding="utf-8")
    )
    report = [
        "# Week 5 verification report",
        "",
        summary,
        "",
        "Application and simulator line coverage: 84% in the recorded local run. Ruff, Black and mypy pass. PostgreSQL tests use owned temporary schemas.",
        "",
        "## Concurrency and correctness",
        "",
        "- Two hundred rounds, eight independent assigners per round: exactly one winner in every round.",
        "- Competing SKIP LOCKED workers assign eight different robots to eight different missions.",
        "- Concurrent manual edits with one starting version produce one successful edit.",
        "- Mission progress changes only on robot-confirmed results, with duplicate and reconnect result protection.",
        "- Upgrade/adoption preserves a real legacy command after recreating migration bookkeeping.",
        "- Dry-run, repeat cleanup, platform retention, API age bounds, duplicate ingestion and weighted aggregation pass.",
        "",
        "## Actual simulator acceptance",
        "",
        "```json",
        json.dumps(acceptance, indent=2),
        "```",
        "",
        "The acceptance script creates and queues a two-waypoint mission through HTTP, waits for automatic assignment and real robot results, then restarts the gateway and reads the same persisted mission/history.",
        "",
        "## Query plans",
        "",
        "Fixed fixture: 14 days, 30 robots, 3 sites, 3,000 missions, 12,000 steps and 544,320 Rover samples. No Fari location samples are seeded.",
        "",
        plans["method"],
        "",
        "| Query | Before ms | After ms |",
        "| --- | ---: | ---: |",
        *[f"| {a} | {b} | {c} |" for a, b, c in measurements],
        "",
        "An early bulk-load run, before BRIN maintenance, took 46.484 ms with the index versus 23.331 ms without query indexes and rechecked 529,096 nonmatching rows. That result led to explicit range summarization in the seed and measurement scripts. The recorded final plans above use maintained summaries. See [initial observation](results/brin_bulk_load_observation.json).",
        "",
        "These measurements describe this bounded synthetic fixture and warmed SQL execution, rather than HTTP latency or production capacity. Cleanup must be scheduled in deployment; API filtering applies retention immediately. Runtime WebSocket routing still uses one worker.",
        "",
        "Evidence: [pytest output](results/pytest.txt), [full query plans](results/query_plans.json), [worked queries](W05_Query_Examples.md), [seed description](results/seed_dataset.json).",
        "",
    ]
    (ROOT / "W05_Test_Report.md").write_text("\n".join(report), encoding="utf-8")
    print("Built data model document and Markdown reference")


if __name__ == "__main__":
    main()
