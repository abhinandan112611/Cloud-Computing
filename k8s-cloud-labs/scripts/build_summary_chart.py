"""Generate empirical summary SVG chart for k8s-cloud-labs directly from committed lab results."""
import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CSV_PATH = ROOT / "03-docker-microservices-loadtest" / "results" / "resource_analysis.csv"
OUT = ROOT / "assets" / "cloud-labs-summary.svg"


def load_docker_csv():
    rows = []
    with CSV_PATH.open("r", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            rows.append((int(r["concurrency"]), float(r["total_cpu"]), float(r["total_memory_mib"])))
    return rows


def build_svg() -> str:
    docker_rows = load_docker_csv()
    w, h = 900, 360

    lines = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">',
        '  <defs><style>',
        '    .bg { fill: #0f172a; }',
        '    .card { fill: #1e293b; rx: 12; }',
        '    .title { fill: #f8fafc; font: 700 17px system-ui, -apple-system, sans-serif; }',
        '    .panel-title { fill: #e2e8f0; font: 700 13.5px system-ui, -apple-system, sans-serif; }',
        '    .sub { fill: #94a3b8; font: 400 11.5px system-ui, -apple-system, sans-serif; }',
        '    .label { fill: #cbd5e1; font: 600 12px system-ui, -apple-system, sans-serif; }',
        '    .val { fill: #f8fafc; font: 700 12px ui-monospace, SFMono-Regular, monospace; }',
        '    .axis { fill: #64748b; font: 500 10.5px ui-monospace, SFMono-Regular, monospace; }',
        '  </style></defs>',
        f'  <rect class="bg" width="{w}" height="{h}" rx="14"/>',
        '  <text x="26" y="34" class="title">Empirical Cloud &amp; Virtualization Benchmark Highlights</text>',
        '  <text x="26" y="53" class="sub">Generated directly from committed Lab 01 (sysbench) &amp; Lab 03 (resource_analysis.csv) measurements</text>',
        # Left card: Hypervisor benchmark
        '  <rect x="24" y="72" width="414" height="264" rx="12" fill="#1e293b"/>',
        '  <text x="42" y="100" class="panel-title">Lab 01: Type-1 vs Type-2 Hypervisor CPU</text>',
        '  <text x="42" y="118" class="sub">sysbench --cpu-max-prime=20000 (2 vCPU · 2 GB RAM)</text>',
        '  <text x="42" y="162" class="label">Proxmox VE (Type-1 KVM)</text>',
        '  <rect x="42" y="170" width="320" height="28" rx="6" fill="#10b981"/>',
        '  <text x="54" y="189" class="val">1,716.69 events/s (+25.79%)</text>',
        '  <text x="42" y="232" class="label">VMware Workstation (Type-2 Hosted)</text>',
        '  <rect x="42" y="240" width="254" height="28" rx="6" fill="#6366f1"/>',
        '  <text x="54" y="259" class="val">1,364.78 events/s (baseline)</text>',
        '  <text x="42" y="308" class="sub">Average latency reduced by 20.55% on bare-metal KVM</text>',
        # Right card: Docker microservices memory & CPU scaling
        '  <rect x="462" y="72" width="414" height="264" rx="12" fill="#1e293b"/>',
        '  <text x="480" y="100" class="panel-title">Lab 03: Docker Microservices Load Scaling</text>',
        '  <text x="480" y="118" class="sub">Total Memory (MiB) &amp; CPU (%) across 1–16 concurrency</text>',
    ]

    max_mem = 120.0
    start_x = 498
    bar_w = 48
    gap = 24
    base_y = 292
    chart_h = 135

    for idx, (conc, cpu, mem) in enumerate(docker_rows):
        x = start_x + idx * (bar_w + gap)
        bh = (mem / max_mem) * chart_h
        y = base_y - bh
        lines.append(f'  <rect x="{x}" y="{y:.1f}" width="{bar_w}" height="{bh:.1f}" rx="5" fill="#38bdf8"/>')
        lines.append(f'  <text x="{x + bar_w / 2:.1f}" y="{y - 6:.1f}" text-anchor="middle" class="val">{mem:.0f}M</text>')
        lines.append(f'  <text x="{x + bar_w / 2:.1f}" y="{base_y + 15}" text-anchor="middle" class="axis">C={conc}</text>')
        lines.append(f'  <text x="{x + bar_w / 2:.1f}" y="{base_y + 30}" text-anchor="middle" class="sub">{cpu:.1f}%</text>')

    lines.append('</svg>')
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(build_svg(), encoding="utf-8")
    print(f"Wrote {OUT}")
