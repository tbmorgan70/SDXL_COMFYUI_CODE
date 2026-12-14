#!/usr/bin/env python3
"""
Local server for the Modular Prompt Builder (v2 page and the legacy page).

Usage:
1. Double-click START_SERVER.bat, or
2. Run: python start_server.py
3. The v2 page opens in your browser.

The server only accepts connections from this PC (127.0.0.1). Besides serving the pages and
pack files it lets the v2 page save prompt batches straight to a .txt file and store recipes
in the recipes/ folder.
"""

import socket
import sys
import webbrowser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from builder_server import make_server  # noqa: E402

PORT = 8000
V2_PAGE = "modular_builder_v2.html"
LEGACY_PAGE = "modular_prompt_builder.html"


def find_available_port(start_port=PORT):
    """First free port on 127.0.0.1 from start_port, or None."""
    for port in range(start_port, start_port + 100):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    return None


def main():
    script_dir = Path(__file__).resolve().parent

    print("Modular Prompt Builder server")
    print("=" * 50)

    port = find_available_port(PORT)
    if port is None:
        print("Could not find an available port!")
        input("Press Enter to exit...")
        return

    try:
        httpd = make_server(script_dir, port)
    except OSError as e:
        print(f"Server error: {e}")
        input("Press Enter to exit...")
        return

    url = f"http://127.0.0.1:{port}"
    print(f"Serving:        {script_dir}")
    print(f"Builder v2:     {url}/{V2_PAGE}")
    print(f"Legacy builder: {url}/{LEGACY_PAGE}")
    print("")
    print("Press Ctrl+C to stop the server")
    print("=" * 50)

    try:
        webbrowser.open(f"{url}/{V2_PAGE}")
    except Exception:
        print(f"Could not open the browser. Please visit: {url}/{V2_PAGE}")

    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\nServer stopped by user")
    finally:
        httpd.server_close()


if __name__ == "__main__":
    main()
