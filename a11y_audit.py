#!/usr/bin/env python3
"""Run axe-core WCAG 2.2 AA color-contrast audit on Growth Rocks portfolio HTML screens."""
import os
import sys
import threading
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from playwright.sync_api import sync_playwright

AXE_CANDIDATE_PATHS = [
    os.path.join(os.path.dirname(os.path.abspath(__file__)), "node_modules/axe-core/axe.min.js"),
    "/tmp/a11y_tools/node_modules/axe-core/axe.min.js",
]
AXE_CDN_URL = "https://cdnjs.cloudflare.com/ajax/libs/axe-core/4.10.2/axe.min.js"

SCREENS = [
    ("project-onboarding.html", (1440, 900)),
    ("official-portfolio.html", (1440, 900)),
    ("glassmorphic-animated.html", (1440, 900)),
    ("mobile-prototype.html", (390, 844)),
    ("obsidian-crimson.html", (1440, 900)),
    ("debugged-portfolio.html", (1440, 900)),
]


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


def start_server(directory: str):
    handler = lambda *args, **kwargs: QuietHandler(*args, directory=directory, **kwargs)
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, port


def inject_axe(page):
    for path in AXE_CANDIDATE_PATHS:
        if os.path.exists(path):
            page.add_script_tag(path=path)
            return
    page.add_script_tag(url=AXE_CDN_URL)


def audit_directory(directory: str) -> int:
    server, port = start_server(directory)
    total_nodes = 0
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True, args=["--no-sandbox"])
            for filename, (width, height) in SCREENS:
                filepath = os.path.join(directory, filename)
                if not os.path.exists(filepath):
                    print(f"[MISSING] {filename} not found in {directory}")
                    total_nodes += 1
                    continue
                context = browser.new_context(viewport={"width": width, "height": height})
                page = context.new_page()
                url = f"http://127.0.0.1:{port}/{filename}"
                page.goto(url, wait_until="networkidle", timeout=30000)
                page.wait_for_timeout(1000)
                # Activate scroll-revealed sections immediately so settled styles are audited
                page.evaluate("""() => {
                    document.querySelectorAll('.reveal-on-scroll').forEach(el => {
                        el.style.transition = 'none';
                        el.classList.add('active');
                        el.style.opacity = '1';
                        el.style.transform = 'none';
                    });
                }""")
                page.wait_for_timeout(150)
                inject_axe(page)
                results = page.evaluate("""async () => {
                    return await axe.run(document, {
                        runOnly: { type: 'rule', values: ['color-contrast'] }
                    });
                }""")
                violations = results.get("violations", [])
                nodes = [n for v in violations for n in v.get("nodes", [])]
                total_nodes += len(nodes)
                print(f"=== {filename}: {len(nodes)} color-contrast violation node(s) ===")
                for i, n in enumerate(nodes, 1):
                    d = n.get("any", [{}])[0].get("data", {}) if n.get("any") else {}
                    ratio = d.get("contrastRatio", "?")
                    fg = d.get("fgColor", "?")
                    bg = d.get("bgColor", "?")
                    exp = d.get("expectedContrastRatio", "?")
                    print(f"  {i}. ratio={ratio} (expected {exp}) fg={fg} bg={bg} | {n.get('html', '')[:140]}")
                context.close()
            browser.close()
    finally:
        server.shutdown()
    print(f"\nTOTAL color-contrast violation nodes across all six screens: {total_nodes}")
    return total_nodes


if __name__ == "__main__":
    target_dir = sys.argv[1] if len(sys.argv) > 1 else os.path.dirname(os.path.abspath(__file__))
    total = audit_directory(target_dir)
    sys.exit(0 if total == 0 else 1)
