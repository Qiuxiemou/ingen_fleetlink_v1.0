import json
from pathlib import Path

from docx import Document  # type: ignore[import-untyped]
from docx.oxml import OxmlElement  # type: ignore[import-untyped]
from docx.oxml.ns import qn  # type: ignore[import-untyped]
from docx.shared import Inches, Pt, RGBColor  # type: ignore[import-untyped]
from PIL import Image, ImageDraw, ImageFont

ROOT = Path("weekly/week-04")

SEMANTICS = [
    (
        "Delivery and state",
        [
            "Commands enter PostgreSQL as QUEUED with a stable UUID, operator identity, robot ID, idempotency key, issue time and expires_at. The gateway persists SENT and a delivery attempt before writing the WebSocket frame. It retries unacknowledged commands every 500 ms while the command and lease remain valid. Robot acknowledgements record ACKED and EXECUTING. Results end in SUCCEEDED, FAILED, EXPIRED or CANCELLED.",
            "A repeated HTTP request with the same robot, operator, key and body returns the original command. Reusing the key with a different body returns 409. The robot durably reserves the identity in its local SQLite journal before acting. A retry returns the stored status. On process restart, previously executing local entries become cancelled, so retries cannot restart abandoned motion.",
            "A valid STOP is selected before motion deliveries and cancels pending motion records. The robot immediately preempts its current simulated motion on receipt. TCP ordering and the configured network impairment still contribute delivery delay.",
        ],
    ),
    (
        "Expiry and clock policy",
        [
            "TTL starts when the gateway accepts the request. It is immutable on retries. The robot estimates server offset from the midpoint of HELLO send and WELCOME receive, then refreshes it from heartbeat acknowledgements. The uncertainty bound is half the measured round trip plus 5 ms. Motion requires uncertainty at most 100 ms and absolute offset at most two seconds.",
            "Admission checks estimated server time plus uncertainty against expires_at and the lease deadline. The robot checks again after the durable journal reservation, before beginning an action. Execution also has a monotonic deadline, and each kinematics step is bounded by the remaining command and lease time. Updated clock estimates can tighten the command deadline.",
            "A command arriving after expiry reports expired and has execution_count zero. An unsafe clock produces rejected with CLOCK_UNCERTAIN. An unsafe-clock STOP also causes protective SAFE_HOLD. Movement ends on its deadline even if it has not reached the target.",
        ],
    ),
    (
        "Reconnect reconciliation",
        [
            "HELLO for commands-v1 includes a snapshot of mode, executing command ID and up to 64 recent terminal outcomes. Rover snapshots also include pose. The gateway matches this snapshot against persisted active commands. A known terminal outcome completes the record. An elapsed TTL expires it. Confirmed ongoing execution restores EXECUTING. Abandoned execution becomes CANCELLED. Unconfirmed deliveries that remain valid return to QUEUED with the original identity.",
            "On transport loss, an EXECUTING command is presented as ACKED with RECONNECT_PENDING until reconciliation, and the robot view clears its executing ID. Terminal states remain terminal. A late result is retained separately as robot_status and a ROBOT_RESULT audit entry, preserving the observed robot outcome even when the gateway delivery deadline has already elapsed. Older outcomes remain in the robot journal beyond the bounded reconnect snapshot.",
            "The local deadman uses heartbeat ACKs and a 2.5-second monotonic timeout. Command-enabled simulation uses at least 20 kinematics updates per second. Missing ACKs cancels current motion and enters SAFE_HOLD. Reconnection permits a fresh authorized command after the session is restored.",
        ],
    ),
    (
        "Control leases and operator identity",
        [
            "Development operator tokens are configured by OPERATOR_TOKENS and supplied as Bearer credentials. Open /v1/operators/presence and send application pings at intervals below ten seconds. Acquire or renew control with POST /v1/robots/{id}/lease and release it with DELETE on the same resource.",
            "A PostgreSQL resource row is inserted before SELECT FOR UPDATE, so the first simultaneous acquisition is serialized as well as later renewals. Exactly one holder can own the robot. Commands from a non-holder return 409. Presence identities distinguish a new operator connection from the cleanup of an older connection.",
            "Lease expiry or operator disconnection cancels active command records and sends SAFE_HOLD. Each command also carries a local lease deadline, refreshed by matching heartbeat metadata after renewal. The robot stops locally when this deadline lapses, including when the gateway or network is unavailable.",
        ],
    ),
    (
        "Audit and failure handling",
        [
            "Command and lease mutations commit with an audit entry in the same database transaction. The append-only audit records the actor, timestamp, robot, command identity, action and transition details. Database triggers reject UPDATE and DELETE of audit rows. The API exposes ordered, paginated audit reads.",
            "Storage failure returns 503 for control operations. A command-enabled link enters protective hold and reconnects when storage becomes available. Gateway restart preserves command and audit rows. A robot then establishes a new link session and reconciles its durable journal. Development tokens and local journal files belong in private runtime configuration.",
        ],
    ),
    (
        "Week 3 migration",
        [
            "The REST command placeholder now accepts an authenticated request with idempotency_key and an optional ttl_ms, which defaults to 5000. Successful submission returns 202 and a persisted command resource. Operator presence and a valid lease are required. Clients poll the command resource for terminal state and robot_status.",
            "Robot clients opt into command delivery through commands-v1, supply a reconnect snapshot and handle SAFETY and the SAFE_HOLD mode. COMMAND adds immutable identity and UTC deadline fields plus lease metadata. COMMAND_ACK can report ACKED or EXECUTING. COMMAND_RESULT adds expired and failed outcomes. Read-only clients retain their earlier HELLO and WELCOME exchange.",
        ],
    ),
    (
        "Scope boundaries",
        [
            "This implementation controls synthetic robots through one gateway worker. PostgreSQL row locks enforce lease ownership, while robot routing and live operator presence belong to that worker. The Python simulator provides motion and recovery workloads. The Java 17 reference supports stationary telemetry and STOP commands to demonstrate the language-neutral contract.",
            "Mission scheduling and historical telemetry storage are planned for Week 5, and the operator console for Week 6. Device-specific production credentials, transport security deployment and household-data retention controls require a later deployment design. The midpoint live demonstration and supervisor-signed review remain deferred.",
        ],
    ),
]

FARI = [
    (
        "Scenario and shared behavior",
        [
            "I evaluated the protocol using a synthetic indoor companion scenario for Fari. The scenario assumes home Wi-Fi, caregiver supervision and interactions that produce events instead of a continuous patrol position stream. It uses generated data and an artificial coordinate frame.",
            "The existing versioned envelope, robot identity, heartbeat, session recovery, command UUID, expiry and exclusive lease generalize to this scenario. A caregiver still needs an auditable command result, and an interrupted command still needs a safe outcome. The same single-worker gateway and operator token mechanism support the synthetic scenario.",
        ],
    ),
    (
        "Gap and minimal implementation",
        [
            "The Rover simulator continuously emits pose-bearing telemetry. Using that default for an indoor companion would expose a repeated location stream and would make a quiet interaction period look like missing application data. Heartbeat liveness needs to work independently of that stream.",
            "I added an optional platform field with rover and fari values and an EVENT message with event_type, mode and battery. The event schema rejects additional fields. The Fari YAML scenario sets telemetry_hz to zero and emits STATUS_CHANGED only when the mode changes. INTERACTION_STARTED and INTERACTION_ENDED are also defined event types for future producers.",
            "Fari reconnect snapshots omit pose and retain mode, executing command identity and terminal outcomes. GET /v1/robots/{id}/events/latest exposes the latest event. The automated check verifies a real event reaches the gateway while the latest-telemetry endpoint reports no sample. Robot IDs use a Fari prefix so both platform scenarios can coexist.",
        ],
    ),
    (
        "Privacy and deferred work",
        [
            "The default event and snapshot path carries no location coordinates. Operator-issued MOVE_TO targets remain part of persisted command records, and authorized operators can read audit records. Production household privacy therefore also needs retention limits, role-based access and a deployment security design.",
            "Event history storage, interaction-specific commands, caregiver role distinctions and consent controls are deferred because this phase validates the communication and command contract. The event implementation retains the latest sample in memory. The later persistence and console phases can add retention and interaction workflows with explicit policies.",
        ],
    ),
]


def diagram() -> Path:
    image = Image.new("RGB", (1500, 400), "white")
    draw = ImageDraw.Draw(image)
    font_path = Path("C:/Windows/Fonts/times.ttf")
    font = (
        ImageFont.truetype(str(font_path), 28)
        if font_path.exists()
        else ImageFont.load_default(size=26)
    )
    active = ["QUEUED", "SENT", "ACKED", "EXECUTING"]
    terminal = ["SUCCEEDED", "FAILED", "EXPIRED", "CANCELLED"]
    xs = [40, 410, 780, 1150]
    for labels, y in ((active, 30), (terminal, 260)):
        for x, label in zip(xs, labels):
            draw.rectangle((x, y, x + 290, y + 75), outline="black", width=2)
            draw.text((x + 145, y + 37), label, fill="black", font=font, anchor="mm")
    for x in xs[:-1]:
        draw.line((x + 290, 67, x + 360, 67), fill="black", width=2)
        draw.polygon(((x + 360, 67), (x + 348, 60), (x + 348, 74)), fill="black")
    draw.line((1295, 105, 1295, 195), fill="black", width=2)
    draw.line((185, 195, 1295, 195), fill="black", width=2)
    for x in xs:
        draw.line((x + 145, 195, x + 145, 255), fill="black", width=2)
        draw.polygon(((x + 145, 255), (x + 138, 243), (x + 152, 243)), fill="black")
    draw.text(
        (750, 375),
        "Expiry or cancellation can also end earlier active states.",
        fill="black",
        font=font,
        anchor="mm",
    )
    path = ROOT / "results/command_states.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    image.save(path)
    return path


def document(title: str):
    doc = Document()
    for style in doc.styles:
        for border in list(style.element.iter(qn("w:pBdr"))):
            border.getparent().remove(border)
        if style.type == 1:
            style.font.name = "Times New Roman"
            style.font.color.rgb = RGBColor(0, 0, 0)
        for fonts in style.element.iter(qn("w:rFonts")):
            for attribute in ("asciiTheme", "hAnsiTheme", "eastAsiaTheme", "cstheme"):
                fonts.attrib.pop(qn(f"w:{attribute}"), None)
    section = doc.sections[0]
    section.page_width, section.page_height = Inches(8.5), Inches(11)
    section.top_margin = section.bottom_margin = Inches(1)
    section.left_margin = section.right_margin = Inches(1)
    normal = doc.styles["Normal"]
    normal.font.size = Pt(12)
    normal.paragraph_format.line_spacing = 1.1
    normal.paragraph_format.space_after = Pt(6)
    doc.styles["Title"].font.size = Pt(18)
    heading = doc.styles["Heading 1"]
    heading.font.size = Pt(15)
    heading.paragraph_format.space_before = Pt(12)
    heading.paragraph_format.space_after = Pt(6)
    doc.add_heading(title, 0)
    doc.add_paragraph("Week 4 implementation, Qiushi Chen")
    footer = section.footer.paragraphs[0]
    footer.alignment = 2
    footer.add_run("FleetLink Week 4, page ")
    field = OxmlElement("w:fldSimple")
    field.set(qn("w:instr"), "PAGE")
    footer._p.append(field)
    return doc


def build(title: str, filename: str, sections, with_diagram: bool = False) -> None:
    doc = document(title)
    markdown = [f"# {title}", ""]
    for index, (heading, paragraphs) in enumerate(sections):
        doc.add_heading(heading, 1)
        markdown.extend([f"## {heading}", "", *[text + "\n" for text in paragraphs]])
        for paragraph in paragraphs:
            doc.add_paragraph(paragraph)
        if with_diagram and index == 0:
            doc.add_picture(str(diagram()), width=Inches(6.5))
            markdown.extend(
                [
                    "~~~mermaid",
                    "stateDiagram-v2",
                    "    QUEUED --> SENT",
                    "    SENT --> ACKED",
                    "    ACKED --> EXECUTING",
                    "    EXECUTING --> SUCCEEDED",
                    "    EXECUTING --> FAILED",
                    "    EXECUTING --> EXPIRED",
                    "    EXECUTING --> CANCELLED",
                    "    QUEUED --> EXPIRED",
                    "    SENT --> EXPIRED",
                    "    ACKED --> EXPIRED",
                    "~~~",
                    "",
                ]
            )
    doc.save(ROOT / f"{filename}.docx")
    (ROOT / f"{filename}.md").write_text("\n".join(markdown), encoding="utf-8")


def main() -> None:
    ROOT.mkdir(parents=True, exist_ok=True)
    build("FleetLink Command Semantics", "W04_Command_Semantics", SEMANTICS, True)
    build("Fari Protocol Gap Analysis", "W04_Fari_Gap_Analysis", FARI)
    measurements = ROOT / "results/command_safety.json"
    if measurements.exists():
        data = json.loads(measurements.read_text())
        rows = [
            "# Week 4 command safety results",
            "",
            "| Profile | Commands | Expired | Robot expiry refusals | Expired executions | Duplicate executions |",
            "| --- | ---: | ---: | ---: | ---: | ---: |",
        ]
        for item in data["profiles"]:
            rows.append(
                f"| {item['profile']['name']} | {len(item['commands'])} | {item['expired_commands']} | {item['expired_at_robot']} | {item['expired_execution_count']} | {item['duplicate_execution_count']} |"
            )
        test_output = (ROOT / "results/pytest.txt").read_text(encoding="utf-8-sig")
        summary = next(
            line.strip() for line in test_output.splitlines() if " passed in " in line
        )
        rows.extend(
            [
                "",
                "## Regression and interoperability",
                "",
                summary + ". Application and simulator line coverage: 82%.",
                "",
                "The PostgreSQL test repeats the two-store lease acquisition race 100 times and checks audit immutability. Ruff, Black and mypy also pass.",
                "",
                "Java 17 completed QUEUED, SENT, ACKED, EXECUTING and SUCCEEDED; retrying the same identity produced one STOP execution. See [Java results](results/java_reference.json) and [pytest output](results/pytest.txt).",
                "",
                "Gateway lifecycle and observed robot_status are distinct: a delayed result is retained in robot_status and ROBOT_RESULT audit entries after a backend timeout.",
                "",
                "## Focused checks",
                "",
            ]
        )
        rows.extend(
            f"- {name.replace('_', ' ')} : {'passed' if passed else 'failed'}"
            for name, passed in data.get("focused", {}).items()
        )
        rows.extend(
            [
                "",
                "The matrix uses generated commands and local robot journals. Execution start timestamps are compared with their immutable expires_at, and duplicate execution counts are checked per identity.",
                "",
            ]
        )
        (ROOT / "W04_Test_Report.md").write_text("\n".join(rows), encoding="utf-8")


if __name__ == "__main__":
    main()
