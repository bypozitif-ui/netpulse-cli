#!/usr/bin/env python3
"""
NetPulse CLI - Zero-install Server & Network Diagnostics Tool
"""

import argparse
import concurrent.futures
import datetime
import json
import os
import platform
import shutil
import socket
import ssl
import sys
import time
import urllib.request
import urllib.error

try:
    from rich.console import Console
    from rich.panel import Panel
    from rich.table import Table
    from rich import box
    HAS_RICH = True
except ImportError:
    HAS_RICH = False

# ==========================================================
# BRANDING CONFIGURATION (Edit these two lines for your brand)
# ==========================================================
BRAND_NAME = "İnci Bilgi Teknolojileri"
BRAND_URL = "https://incibt.com"
VERSION = "1.0.0"

DEFAULT_PORTS = [21, 22, 25, 53, 80, 110, 143, 443, 445, 3306, 3389, 5432, 8080, 8443]
PORT_NAMES = {
    21: "FTP", 22: "SSH", 25: "SMTP", 53: "DNS", 80: "HTTP",
    110: "POP3", 143: "IMAP", 443: "HTTPS", 445: "SMB",
    3306: "MySQL", 3389: "RDP", 5432: "PostgreSQL", 8080: "HTTP-Alt", 8443: "HTTPS-Alt"
}


def check_dns(host: str) -> dict:
    start = time.perf_counter()
    try:
        ips = list({info[4][0] for info in socket.getaddrinfo(host, None)})
        latency_ms = round((time.perf_counter() - start) * 1000, 2)
        return {"status": "OK", "ips": ips, "latency_ms": latency_ms}
    except Exception as exc:
        return {"status": "FAIL", "error": str(exc), "latency_ms": None}


def check_single_port(host: str, port: int, timeout: float = 1.2) -> dict:
    start = time.perf_counter()
    try:
        with socket.create_connection((host, port), timeout=timeout):
            latency_ms = round((time.perf_counter() - start) * 1000, 2)
            return {
                "port": port,
                "service": PORT_NAMES.get(port, "TCP"),
                "open": True,
                "latency_ms": latency_ms,
            }
    except Exception:
        return {
            "port": port,
            "service": PORT_NAMES.get(port, "TCP"),
            "open": False,
            "latency_ms": None,
        }


def scan_ports(host: str, ports: list[int], timeout: float = 1.2) -> list[dict]:
    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=min(32, len(ports) or 1)) as executor:
        futures = [executor.submit(check_single_port, host, p, timeout) for p in ports]
        for f in concurrent.futures.as_completed(futures):
            results.append(f.result())
    return sorted(results, key=lambda x: x["port"])


def check_ssl(host: str, port: int = 443, timeout: float = 3.0) -> dict:
    context = ssl.create_default_context()
    try:
        with socket.create_connection((host, port), timeout=timeout) as sock:
            with context.wrap_socket(sock, server_hostname=host) as ssock:
                cert = ssock.getpeercert()
                not_after = cert.get("notAfter")
                expiry_dt = datetime.datetime.strptime(not_after, "%b %d %H:%M:%S %Y %Z").replace(
                    tzinfo=datetime.timezone.utc
                )
                now = datetime.datetime.now(datetime.timezone.utc)
                days_left = (expiry_dt - now).days
                issuer_dict = dict(x[0] for x in cert.get("issuer", []))
                issuer = issuer_dict.get("organizationName") or issuer_dict.get("commonName", "Unknown")
                return {
                    "status": "VALID" if days_left > 0 else "EXPIRED",
                    "days_left": days_left,
                    "expires_on": expiry_dt.strftime("%Y-%m-%d"),
                    "issuer": issuer,
                }
    except Exception as exc:
        return {"status": "UNAVAILABLE", "error": str(exc)}


def check_http(host: str) -> dict:
    for scheme in ("https", "http"):
        url = f"{scheme}://{host}"
        start = time.perf_counter()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": f"NetPulse-CLI/{VERSION}"})
            with urllib.request.urlopen(req, timeout=4.0) as resp:
                ttfb_ms = round((time.perf_counter() - start) * 1000, 2)
                return {
                    "status": "OK",
                    "url": resp.geturl(),
                    "http_code": resp.status,
                    "ttfb_ms": ttfb_ms,
                    "server": resp.headers.get("Server", "N/A"),
                }
        except urllib.error.HTTPError as e:
            ttfb_ms = round((time.perf_counter() - start) * 1000, 2)
            return {
                "status": "HTTP_ERROR",
                "url": url,
                "http_code": e.code,
                "ttfb_ms": ttfb_ms,
                "server": e.headers.get("Server", "N/A") if e.headers else "N/A",
            }
        except Exception:
            continue
    return {"status": "UNREACHABLE"}


def get_system_health() -> dict:
    disk = shutil.disk_usage(os.path.abspath(os.sep))
    total_gb = round(disk.total / (1024**3), 1)
    free_gb = round(disk.free / (1024**3), 1)
    used_pct = round(((disk.total - disk.free) / disk.total) * 100, 1)

    local_ip = "127.0.0.1"
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("8.8.8.8", 80))
            local_ip = s.getsockname()[0]
    except Exception:
        pass

    return {
        "hostname": socket.gethostname(),
        "os": f"{platform.system()} {platform.release()}",
        "arch": platform.machine(),
        "local_ip": local_ip,
        "cpu_cores": os.cpu_count() or 1,
        "disk_free_gb": free_gb,
        "disk_total_gb": total_gb,
        "disk_used_pct": used_pct,
    }


def export_report(filepath: str, data: dict) -> None:
    if filepath.lower().endswith(".json"):
        with open(filepath, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
        return

    lines = [
        f"# NetPulse Diagnostic Report",
        f"- **Generated:** {data['timestamp']}",
        f"- **Target:** `{data.get('target', 'Local System')}`",
        "",
        "## System Health",
        f"- **Hostname:** {data['system']['hostname']} ({data['system']['local_ip']})",
        f"- **OS:** {data['system']['os']} ({data['system']['arch']})",
        f"- **Disk:** {data['system']['disk_free_gb']} GB free / {data['system']['disk_total_gb']} GB ({data['system']['disk_used_pct']}% used)",
    ]

    if "dns" in data:
        lines.extend([
            "",
            "## DNS & Web",
            f"- **DNS Status:** {data['dns']['status']} ({', '.join(data['dns'].get('ips', []))}) - `{data['dns'].get('latency_ms')} ms`",
            f"- **HTTP Status:** {data['http'].get('status')} (Code: {data['http'].get('http_code', 'N/A')}, TTFB: `{data['http'].get('ttfb_ms', 'N/A')} ms`)",
            f"- **SSL Status:** {data['ssl'].get('status')} (Expires: {data['ssl'].get('expires_on', 'N/A')}, Days Left: {data['ssl'].get('days_left', 'N/A')})",
            "",
            "## Port Scan",
            "| Port | Service | State | Latency |",
            "| :--- | :--- | :--- | :--- |",
        ])
        for p in data["ports"]:
            state = "OPEN" if p["open"] else "CLOSED"
            lat = f"{p['latency_ms']} ms" if p["latency_ms"] is not None else "-"
            lines.append(f"| {p['port']} | {p['service']} | {state} | {lat} |")

    lines.extend(["", "---", f"*Generated by NetPulse CLI • Powered by [{BRAND_NAME}]({BRAND_URL})*"])
    with open(filepath, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))


def render_rich(data: dict) -> None:
    console = Console()
    console.print(
        Panel.fit(
            f"[bold cyan]NetPulse CLI v{VERSION}[/bold cyan] — Server & Network Diagnostics",
            border_style="cyan",
        )
    )

    sys_info = data["system"]
    sys_table = Table(title="Local System Summary", box=box.ROUNDED, show_header=False)
    sys_table.add_row("Hostname / IP", f"{sys_info['hostname']} ({sys_info['local_ip']})")
    sys_table.add_row("OS / Arch", f"{sys_info['os']} ({sys_info['arch']}) • {sys_info['cpu_cores']} Cores")
    sys_table.add_row(
        "Primary Disk",
        f"{sys_info['disk_free_gb']} GB Free / {sys_info['disk_total_gb']} GB ({sys_info['disk_used_pct']}% Used)",
    )
    console.print(sys_table)

    if "dns" in data:
        net_table = Table(title=f"Target Diagnostics: {data['target']}", box=box.ROUNDED)
        net_table.add_column("Check", style="bold")
        net_table.add_column("Status")
        net_table.add_column("Details")

        dns = data["dns"]
        if dns["status"] == "OK":
            net_table.add_row("DNS Lookup", "[green]OK[/green]", f"{', '.join(dns['ips'])} ({dns['latency_ms']} ms)")
        else:
            net_table.add_row("DNS Lookup", "[red]FAIL[/red]", dns.get("error", "Resolution failed"))

        http = data["http"]
        if http["status"] in ("OK", "HTTP_ERROR"):
            color = "green" if http["status"] == "OK" else "yellow"
            net_table.add_row(
                "HTTP/HTTPS",
                f"[{color}]{http['http_code']}[/{color}]",
                f"{http['url']} • TTFB: {http['ttfb_ms']} ms • Server: {http['server']}",
            )
        else:
            net_table.add_row("HTTP/HTTPS", "[red]UNREACHABLE[/red]", "No HTTP/HTTPS response")

        ssl_info = data["ssl"]
        if ssl_info["status"] == "VALID":
            days = ssl_info["days_left"]
            color = "green" if days > 30 else ("yellow" if days > 7 else "red")
            net_table.add_row(
                "SSL Certificate",
                f"[{color}]{days} days left[/{color}]",
                f"Expires: {ssl_info['expires_on']} • Issuer: {ssl_info['issuer']}",
            )
        else:
            net_table.add_row("SSL Certificate", "[dim]N/A[/dim]", ssl_info.get("error", "No TLS certificate"))

        console.print(net_table)

        port_table = Table(title="TCP Port Reachability", box=box.ROUNDED)
        port_table.add_column("Port", justify="right")
        port_table.add_column("Service")
        port_table.add_column("State")
        port_table.add_column("Latency", justify="right")

        for p in data["ports"]:
            state_str = "[bold green]OPEN[/bold green]" if p["open"] else "[dim]CLOSED[/dim]"
            lat_str = f"{p['latency_ms']} ms" if p["latency_ms"] is not None else "-"
            port_table.add_row(str(p["port"]), p["service"], state_str, lat_str)

        console.print(port_table)

    console.print(f"[dim]Powered by {BRAND_NAME} • {BRAND_URL}[/dim]\n")


def render_plain(data: dict) -> None:
    print(f"=== NetPulse CLI v{VERSION} ===")
    sys_info = data["system"]
    print(f"Host: {sys_info['hostname']} ({sys_info['local_ip']}) | OS: {sys_info['os']}")
    print(f"Disk: {sys_info['disk_free_gb']}GB free / {sys_info['disk_total_gb']}GB ({sys_info['disk_used_pct']}% used)")
    if "dns" in data:
        print(f"\nTarget: {data['target']}")
        print(f"DNS: {data['dns']}")
        print(f"HTTP: {data['http']}")
        print(f"SSL: {data['ssl']}")
        print("\nPorts:")
        for p in data["ports"]:
            print(f"  {p['port']}/tcp ({p['service']}): {'OPEN' if p['open'] else 'CLOSED'}")
    print(f"\nPowered by {BRAND_NAME} ({BRAND_URL})")


def main():
    parser = argparse.ArgumentParser(description="NetPulse CLI - Fast Server & Network Diagnostics")
    parser.add_argument("-t", "--target", help="Domain or IP address to diagnose (e.g., example.com)")
    parser.add_argument("-p", "--ports", help="Comma-separated ports to scan (default: common server ports)")
    parser.add_argument("-l", "--local", action="store_true", help="Run local system check only")
    parser.add_argument("-e", "--export", help="Export report to .md or .json file")
    args = parser.parse_args()

    target = args.target
    if not target and not args.local:
        if len(sys.argv) == 1:
            target = input("Enter target domain or IP (leave empty for local check): ").strip()
            if not target:
                args.local = True

    ports = DEFAULT_PORTS
    if args.ports:
        ports = [int(p.strip()) for p in args.ports.split(",") if p.strip().isdigit()]

    report_data = {
        "timestamp": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "system": get_system_health(),
    }

    if target:
        clean_target = target.replace("https://", "").replace("http://", "").split("/")[0]
        report_data["target"] = clean_target
        report_data["dns"] = check_dns(clean_target)
        report_data["http"] = check_http(clean_target)
        report_data["ssl"] = check_ssl(clean_target)
        report_data["ports"] = scan_ports(clean_target, ports)

    if HAS_RICH:
        render_rich(report_data)
    else:
        render_plain(report_data)

    if args.export:
        export_report(args.export, report_data)
        print(f"Report saved to: {args.export}")


if __name__ == "__main__":
    main()
