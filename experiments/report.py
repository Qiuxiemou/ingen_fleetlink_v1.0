"""Build the Week 7 report from the recorded evidence and its reviewed interpretation."""

import csv
import json
from pathlib import Path

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH as Align
from docx.enum.text import WD_TAB_ALIGNMENT as Tab
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

ROOT = Path("weekly/week-07")
DATA = ROOT / "results"


def rows(name):
    with (DATA / name).open(encoding="utf8", newline="") as source:
        return list(csv.DictReader(source))


def saved(name):
    return json.loads((DATA / name).read_text(encoding="utf8"))


def tag(name, **values):
    element = OxmlElement(f"w:{name}")
    for key, value in values.items():
        element.set(qn("w:" + key), str(value))
    return element


def new_document():
    doc = Document()
    section = doc.sections[0]
    section.page_width, section.page_height = Inches(8.5), Inches(11)
    section.left_margin = section.right_margin = Inches(1)
    section.top_margin = section.bottom_margin = Inches(1)
    section.header_distance = section.footer_distance = Inches(0.48)
    props = doc.core_properties
    props.title = "FleetLink patrol quality and performance"
    props.subject = "Week 7 experiments"
    props.author = "Qiushi Chen"
    props.comments = ""
    for name, size in [
        ("Normal", 12),
        ("Title", 18),
        ("Heading 1", 16),
        ("Heading 2", 13),
    ]:
        style = doc.styles[name]
        style.font.name = "Times New Roman"
        fonts = style.element.get_or_add_rPr().rFonts
        for family in ("asciiTheme", "hAnsiTheme"):
            fonts.attrib.pop(qn("w:" + family), None)
        style.font.size = Pt(size)
        style.font.bold = name != "Normal"
        style.font.color.rgb = RGBColor.from_string("16191C")
        fmt = style.paragraph_format
        fmt.space_before = Pt(6 if name == "Heading 2" else 0)
        fmt.space_after = Pt(6 if size <= 13 else 10)
        fmt.line_spacing = 1.1
        pr = style.element.get_or_add_pPr()
        for line in pr.findall(qn("w:pBdr")):
            pr.remove(line)
    for p, left, right in [
        (
            section.header.paragraphs[0],
            "FLEETLINK     /     ENGINEERING REPORT",
            "WEEK 07",
        ),
        (
            section.footer.paragraphs[0],
            "Qiushi Chen     ·     Simulated fleet experiments",
            "",
        ),
    ]:
        p.style = doc.styles["Normal"]
        p.paragraph_format.tab_stops.add_tab_stop(Inches(6.48), Tab.RIGHT)
        r = p.add_run(left + "\t" + right)
        r.font.size = Pt(10)
        r.font.color.rgb = RGBColor.from_string("445464")
        if not right:
            r.add_text("Page ")
            p._p.append(tag("fldSimple", instr="PAGE"))
    return doc


def grid(doc, data, widths, size=10.5):
    table = doc.add_table(rows=0, cols=len(widths))
    table.autofit = False
    for col, width in zip(table.columns, widths, strict=True):
        col.width = Inches(width)
    edges = tag("tblBorders")
    for side in ("top", "bottom", "insideH"):
        edges.append(
            tag(side, val="single", sz=5 if side == "bottom" else 4, color="B3C1C8")
        )
    table._tbl.tblPr.append(edges)
    for i, values in enumerate(data):
        row = table.add_row()
        props = row._tr.get_or_add_trPr()
        props.append(tag("cantSplit"))
        if i == 0:
            props.append(tag("tblHeader"))
        for j, (cell, value) in enumerate(zip(row.cells, values, strict=True)):
            cell.width = Inches(widths[j])
            if i == 0:
                cell._tc.get_or_add_tcPr().append(tag("shd", fill="E6EDF0"))
            p = cell.paragraphs[0]
            p.paragraph_format.space_before = Pt(3)
            p.paragraph_format.space_after = Pt(3)
            p.paragraph_format.line_spacing = 1
            p.alignment = Align.RIGHT if j else Align.LEFT
            r = p.add_run(str(value))
            r.bold = not i
            r.font.size = Pt(size)


def note(doc, text):
    p = doc.add_paragraph()
    p.paragraph_format.space_before = Pt(4)
    r = p.add_run(text)
    r.font.size = Pt(10.5)
    r.italic = True
    r.font.color.rgb = RGBColor.from_string("384D58")


def plot(doc, name, alt):
    p = doc.add_paragraph()
    p.alignment = Align.CENTER
    p.paragraph_format.line_spacing = 1.0
    p.paragraph_format.space_after = Pt(0)
    img = p.add_run().add_picture(str(DATA / name), width=Inches(6.43))
    img._inline.docPr.set("descr", alt)


def page(doc, title):
    p = doc.add_heading(title, level=1)
    p.paragraph_format.page_break_before = True


def patrol(doc):
    qoe = rows("qoe.csv")
    assert len(qoe) == 45 and sum(int(q["attempted"]) for q in qoe) == 54000
    doc.add_heading("FleetLink patrol quality and performance", level=0)
    doc.add_paragraph(
        "All simulated patrols finished at 50 ms of one-way delay with no retries. At 100 ms, none finished. With zero added delay, a 5% retry probability reduced completion to 10–12%. The clock check explains the abrupt drop."
    )
    plot(
        doc,
        "patrol.png",
        "Completion by one-way delay at three modeled loss rates for fleets of one, ten and twenty-five.",
    )
    note(
        doc,
        "Figure 1. Each point covers 100 fleet trials. The dashed line marks 90% completion. The loss setting controls a modeled retry penalty. Curves overlap at zero completion.",
    )
    doc.add_heading("Where patrol becomes unreliable", level=2)
    doc.add_paragraph(
        "For this experiment a route passes if at least 90% of rovers finish and successful laps take at most 25% longer on average than clean laps. Only the clean and 50 ms settings with no loss passed at every size. Mean times rose from about 12.65 to 13.05 seconds (+3.16%). No intermediate delays were tested."
    )
    doc.add_paragraph(
        "Each robot estimates clock uncertainty as half the last clock round trip plus 5 ms. Above 100 ms of uncertainty it rejects or stops motion. A single 200 ms retry can cross this limit. The measured boundary depends on this rule and the retry model."
    )
    doc.add_heading("How the trials ran", level=2)
    doc.add_paragraph(
        "Seeds 1707–1806 cover 15 profiles and three fleet sizes, giving 4,500 trials and 54,000 attempted laps. Each rover starts at the origin after a three-second warm-up and visits four corners of a 3 m square at 1 m/s. Each move has a four-second lifetime. Motion updates at 20 Hz, telemetry at 5 Hz and heartbeats at 1 Hz."
    )
    note(
        doc,
        "Sources in results/ include trials.csv.gz, paired.csv and qoe.csv. Failed laps remain in the completion denominator. Timing is undefined when none finish.",
    )


def missions(doc):
    page(doc, "Live patrols reveal a second limit")
    doc.add_paragraph(
        "A clean virtual link overstates capacity under simultaneous command traffic. Both final direct runs completed at least 23 of 25 routes. With the proxy in the path, the same workload completed zero and then 17. Ten rovers completed every route in all four final checks."
    )
    doc.add_heading("One change at a time on the direct path", level=2)
    table = [["Cumulative change", "10 rovers", "25 rovers", "Reconnects"]]
    stages = [
        ("direct0", "Batched telemetry only"),
        ("direct", "Filter scheduler candidates"),
        ("direct2", "Lock individual lease rows"),
        ("direct3", "Read heartbeats ahead"),
        ("direct-repeat", "Repeat final configuration"),
    ]
    for filename, title in stages:
        ten, fleet = saved(filename + ".json")[-2:]
        table.append(
            [
                title,
                ten["status"].get("SUCCEEDED", 0),
                fleet["status"].get("SUCCEEDED", 0),
                fleet["reconnects"],
            ]
        )
    grid(doc, table, [2.86, 1.08, 1.1, 1.46], 10.5)
    note(
        doc,
        "The middle columns count finished laps with PostgreSQL and one WebSocket observer. The last column counts reconnects during the 25-rover run.",
    )
    doc.add_paragraph(
        "Filtering for assignments due for work added seven completions at ten rovers. Replacing global serialization on selected command operations with PostgreSQL row locks added two more. An eight-frame inbox lets heartbeats pass pending writes. With 25 rovers this added 23 finishes. Sample acknowledgements still wait for commit."
    )
    doc.add_heading("Checks through Toxiproxy and Linux netem", level=2)
    doc.add_paragraph(
        "A one-rover route finished with zero or 50 ms added each way. At 100 ms and at 300 ms with 5% loss the rover rejected motion because its clock estimate was uncertain. At ten rovers on a clean proxy, completions rose from two to ten. At 25, the first optimized run ended with 15 failures and ten paused missions at the 32-second cutoff. The repeat recorded eight lease or clock stops."
    )
    doc.add_paragraph(
        "Both optimized proxy runs had zero reconnects. Host load varied. These spot checks cannot isolate proxy overhead or establish a reliable 25-rover limit. Repeat under controlled CPU load and measure lease refresh and heartbeat queue times before raising concurrency."
    )
    note(
        doc,
        "See live.json, optimized.json, repeat.json and the direct*.json series. Each assigned one-shot mission covers one full lap. The gateway counts a finish only after all four waypoints.",
    )


def links(doc):
    page(doc, "Link timing and command safety")
    data = rows("budget.csv")
    assert len(data) == 14 and sum(int(r["commands"]) for r in data) == 269
    doc.add_paragraph(
        "The clean gateway-to-acknowledgement p95 was 3.58 ms against a 150 ms target. The longest blackout detection time was 2.547 s against 3 s. The largest observed delay from the robot’s own 2.5 s timeout to a safe stop was 15 ms against 500 ms."
    )
    table = [["Profile", "ACKs", "W3 p95", "W7 p95", "Change", "Expired"]]
    names = [
        "Clean",
        "50 ms",
        "100 ms",
        "200 ms",
        "300 ms",
        "Jitter 30 ms",
        "Loss 1%",
        "Loss 5%",
        "Loss 10%",
        "Asymmetric",
        "8 kB/s",
        "5 s blackout",
        "15 s blackout",
        "30 s blackout",
    ]
    for name, r in zip(names, data, strict=True):
        table.append(
            [
                name,
                r["samples"],
                r["week3_ms"],
                r["week7_ms"],
                f'{float(r["delta_ms"]):+.3f}',
                r["expired"],
            ]
        )
    grid(doc, table, [1.65, 0.75, 1.02, 1.02, 1.08, 0.98])
    note(
        doc,
        "Times and changes are in milliseconds. ACKs count Week 7 STOP samples. The independent expiry sweep issued 19 commands per profile and 20 for each blackout.",
    )
    doc.add_paragraph(
        "The three blackouts lasted 5, 15 and 30 seconds. Detection took 2.453, 2.547 and 1.547 seconds. The same session resumed 0.281, 1.109 and 0.375 seconds after restoration, respectively. An earlier sweep took 17.438 seconds to recover from the 5-second outage. Its cause remains unresolved."
    )
    doc.add_paragraph(
        "The probe run reproduced the Week 3 gateway path with history writes off. It timed successful STOP replies, excluding time offline. At 5% loss the two Week 7 sweeps gave 204.970 and 4.926 ms. Small samples and retransmissions make these tails unstable."
    )
    doc.add_paragraph(
        "In a separate PostgreSQL run, 152 of 269 commands expired. Journal checks found zero starts at or after expiry and zero duplicate executions. These checks cover the tested scenarios only."
    )
    note(
        doc,
        "Sources include week-03/results/summary.csv, budget.csv, initial-budget.csv and both evidence JSON files. Probes ran for 25 seconds plus the outage, extended to 80 seconds for the longest case.",
    )


def capacity(doc):
    page(doc, "Telemetry throughput with three consoles")
    data = rows("capacity.csv")
    doc.add_paragraph(
        "At 250 simulated robots, batching increased committed samples from 10.92 to 1,241.47 per second. Console delivery p95 fell from 7,406 to 304 ms. All 250 clients stayed connected in the batched window. The serial run reached 182 concurrent clients in its window and recorded 917 reconnects across the run."
    )
    plot(
        doc,
        "load.png",
        "Serial versus batched database throughput and delivery latency across three fleet sizes.",
    )
    note(
        doc,
        "Figure 2. Delivery runs from the gateway’s recorded telemetry receipt to client decode for each new timestamp observed per viewer. Coalesced updates have no latency sample.",
    )
    table = [["Mode", "Fleet", "Joins/s", "Msgs/s", "CPU %", "MiB", "Rows/s", "p95 ms"]]
    for r in data:
        table.append(
            [
                "Batch" if r["batch"] == "True" else "Serial",
                r["size"],
                *(
                    f"{float(r[k]):.1f}"
                    for k in (
                        "connections_s",
                        "messages_s",
                        "gateway_cpu_pct",
                        "peak_rss_mib",
                        "rows_s",
                        "fanout_p95_ms",
                    )
                ),
            ]
        )
    grid(doc, table, [0.8, 0.58, 0.8, 0.87, 0.78, 0.73, 0.96, 0.98], 10)
    note(
        doc,
        "Joins/s includes the client ramp. Msgs/s counts inbound frames. CPU is gateway process utilization with one logical core at 100%. MiB reports peak sampled resident memory.",
    )
    doc.add_paragraph(
        "A bounded queue holds up to 512 requests. The writer collects at most 256 per group after a 4 ms wait, updates robot state and inserts samples in one transaction. Receipts follow commit. At 50, 100 and 250 robots, throughput increased by 212.64, 463.67 and 1,230.55 rows/s."
    )
    doc.add_paragraph(
        "At 250, py-spy found ingestion in 233 of 439 active thread samples before batching and 71 of 508 after. Snapshot construction appeared 116 times and JSON work 112 times. Stacks overlap. These counts point to serialization and fan-out as the next profiling targets."
    )


def model(doc):
    page(doc, "Predicting an OFFLINE transition")
    results = saved("predictor.json")
    doc.add_paragraph(
        "The random forest scored the highest validation F1 and beat the threshold rule on held-out trials. It caught 46.84% of positive windows sampled once per second. Use its badge to prompt a closer look at the link. Command safeguards make their decisions independently."
    )
    table = [["Model", "Cutoff", "Precision", "Recall", "F1", "Lead (s)"]]
    for label, k in [
        ("Rule", "threshold"),
        ("Logistic", "logistic"),
        ("Random forest", "forest"),
        ("Boosting", "boost"),
    ]:
        r = results["models"][k]
        table.append(
            [
                label,
                "Binary" if k == "threshold" else f'{r["threshold"]:.2f}',
                *(f"{r[a]:.4f}" for a in ("precision", "recall", "f1")),
                f'{r["median_first_lead_s"]:.2f}',
            ]
        )
    grid(doc, table, [1.64, 0.8, 1.08, 1, 0.9, 1.08])
    note(
        doc,
        "Precision, recall and F1 use 21,297 held-out windows. Lead is the median time from the earliest true warning in each ten-second horizon to the gateway’s OFFLINE declaration.",
    )
    doc.add_heading("How much warning does the operator get?", level=2)
    doc.add_paragraph(
        "The forest warned at least once for all 120 visible test outages. Median lead was 7.60 s for gradual fading and 1.05 s for sudden loss. A warning can follow physical disconnection while the heartbeat timeout is pending. Recovery scenarios without an outage produced 358 false positives across 1,442 windows."
    )
    doc.add_paragraph(
        "One rotating rover per trial contributed rolling RTT, trend, jitter, probe misses, heartbeat age and gaps, and telemetry queue depth. A label records a new OFFLINE declaration in the next ten seconds. Incomplete horizons were excluded. All observations from the same seed stay together across sizes and scenarios."
    )
    doc.add_paragraph(
        "Training used 60 seed families, validation 20 and testing 20. A random row split could place nearly identical windows from a single outage on both sides. Validation F1 selected the model and alarm cutoff before test scoring."
    )
    doc.add_heading("When to trust the badge", level=2)
    doc.add_paragraph(
        "All 106,487 windows came from the simulator. The forest has yet to face field traces, a changed radio environment or sustained mission load. Leave the feature disabled outside controlled evaluation until its false-alarm rate and event lead have been checked against representative traces."
    )
    note(
        doc,
        "See W07_Link_Predictor.md, windows.csv.gz and predictor.json. The application flag defaults to off. The local Compose example enables the badge on compatible rovers.",
    )


def method(doc):
    page(doc, "Test environment and reproducibility")
    doc.add_heading("What the simulation includes", level=2)
    doc.add_paragraph(
        "The virtual clock runs the same motion, admission and command journal code as the simulator. Each 36-second trial assumes a valid lease and waits at least 100 ms between steps. Independent delays apply in both directions with 0.5–2 ms jitter. An ordered queue adds 200 ms on a modeled retry. Uplink position adds a fixed share of a synchronous burst of 400-byte frames at 10 Mbit/s."
    )
    doc.add_paragraph(
        "The grid crosses four delays with three retry probabilities. Three additional profiles model a seven-second fade into a blackout, abrupt loss and a fade that recovers. A blackout lasts five seconds. The simulated session resumes 200 ms after restoration and simplifies replay. The live lab measures actual recovery."
    )
    doc.add_paragraph(
        "From dispatch onward, the observer counts time offline or with a missing sample or one at least 2.5 s old. Across all runs the simulation recorded 26,014 stale rover-seconds, 7,200 reconnects, 683 deadman stops and no expired commands. The separate short-lifetime sweep on page 3 exercises expiry."
    )
    doc.add_heading("Host and load procedure", level=2)
    doc.add_paragraph(
        "The Windows host reported build 26300, AMD64 family 25 model 117, 16 logical processors and 31.3 GiB RAM. Tests used Python 3.11.18, one gateway process, PostgreSQL 16, Docker Desktop, Toxiproxy 2.13.0 and Linux netem. Clients shared the host."
    )
    doc.add_paragraph(
        "Each telemetry run used three WebSocket consumers, 5 Hz telemetry and 1 Hz heartbeats, with risk scoring off and no concurrent commands. Ten rovers started every 20 ms. After a three-second warm-up the script sampled for about 15 seconds, checking connections and memory every 200 ms. Each configuration ran once."
    )
    doc.add_paragraph(
        "At 250 rovers py-spy sampled at 40 Hz for 13 seconds. PostgreSQL EXPLAIN ANALYZE with buffers found a backward scan on ix_telemetry_robot_time for the latest 50 samples in 0.091 ms. The conflict-only insert probe took 0.115 ms. Neither probe measures transaction round trips or long-term retention cost."
    )
    note(
        doc,
        "Run the commands in weekly/week-07/README.md. Raw load runs and query plans are in serial.json and after.json. The deployment check exercises the authenticated API, console proxy, advancing telemetry, readiness and the Prometheus target.",
    )


def main():
    doc = new_document()
    for write in (patrol, missions, links, capacity, model, method):
        write(doc)
    doc.save(ROOT / "W07_QoE_and_Performance_Report.docx")


if __name__ == "__main__":
    main()
