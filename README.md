# NetPulse CLI

Zero-install, single-binary server and network diagnostics tool. Analyze DNS latency, open TCP ports, SSL/TLS certificate expiration, HTTP response times, and local system health with a single command.

## Features
- **Zero Installation:** Runs as a standalone executable (`.exe`) or single Python script.
- **All-in-One Network Check:** DNS resolution latency, TCP port reachability, HTTP status/TTFB, and SSL certificate expiry countdown.
- **Instant Reports:** Export diagnostic results directly to Markdown (`.md`) or JSON (`.json`) for tickets and documentation.

## Quick Start

Download `netpulse-cli.exe` from the [Releases](../../releases) page and run:

```bash
netpulse-cli.exe --target example.com
```

### Options
```bash
# Scan custom ports and export report to Markdown
netpulse-cli.exe --target example.com --ports 21,22,80,443,3306,3389,8080 --export report.md

# Run local system & gateway check only
netpulse-cli.exe --local
```

---
*Open-source utility. Customize your brand link inside `src/main.py`.*
