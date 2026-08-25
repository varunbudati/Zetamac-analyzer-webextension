#!/usr/bin/env python3
"""
Chrome native messaging host for the Zetamac -> Obsidian extension.

Two actions:
  {"vaultPath": ..., "filename": ..., "content": ...}  -> write a session note
  {"action": "analyze", "vaultPath": ...}              -> build + open the dashboard

stdout carries the length-prefixed binary protocol and nothing else. All analysis
lives in the shared modules one directory up, so the dashboard never drifts
between the CLI and the extension button.
"""

import os
import sys
import json
import struct
import webbrowser

# Windows: keep stdio binary or CRLF translation corrupts the message framing.
if sys.platform == "win32":
    import msvcrt

    msvcrt.setmode(sys.stdin.fileno(), os.O_BINARY)
    msvcrt.setmode(sys.stdout.fileno(), os.O_BINARY)

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

try:
    import zetamac_core as core
    from zetamac_dashboard import generate_dashboard, OUTPUT_HTML_NAME

    ANALYZER_ERROR = None
except Exception as exc:  # pragma: no cover - surfaced to the popup instead
    core = None
    ANALYZER_ERROR = "Analyzer modules unavailable: %s" % exc


def send_message(message):
    try:
        encoded = json.dumps(message).encode("utf-8")
        sys.stdout.buffer.write(struct.pack("I", len(encoded)))
        sys.stdout.buffer.write(encoded)
        sys.stdout.buffer.flush()
    except Exception as e:
        sys.stderr.write("Error sending response: %s\n" % e)


def read_message():
    try:
        raw_len = sys.stdin.buffer.read(4)
        if len(raw_len) < 4:
            return None
        length = struct.unpack("I", raw_len)[0]
        payload = sys.stdin.buffer.read(length)
        if len(payload) < length:
            return None
        return json.loads(payload.decode("utf-8"))
    except Exception as e:
        sys.stderr.write("Error reading request: %s\n" % e)
        return None


def run_analysis(vault_path):
    if ANALYZER_ERROR:
        return False, ANALYZER_ERROR
    try:
        sessions = core.scan_vault(vault_path)
        if not sessions:
            return False, "No Zetamac session notes found in the vault."
        output_path = os.path.join(vault_path, "analysis", OUTPUT_HTML_NAME)
        generate_dashboard(sessions, output_path)
        webbrowser.open("file:///" + os.path.abspath(output_path).replace("\\", "/"))
        return True, output_path
    except Exception as e:
        return False, str(e)


def write_note(vault_path, filename, content):
    file_path = os.path.join(vault_path, filename)
    if os.path.exists(file_path):
        base, ext = os.path.splitext(filename)
        counter = 1
        while os.path.exists(os.path.join(vault_path, "%s (%d)%s" % (base, counter, ext))):
            counter += 1
        file_path = os.path.join(vault_path, "%s (%d)%s" % (base, counter, ext))
    with open(file_path, "w", encoding="utf-8", newline="") as f:
        f.write(content)
    return file_path


def main():
    msg = read_message()
    if not msg:
        sys.exit(1)

    try:
        action = msg.get("action", "write")
        vault_path = msg.get("vaultPath")
        if not vault_path:
            send_message({"success": False, "error": "Missing parameter: vaultPath"})
            sys.exit(1)

        vault_path = os.path.abspath(vault_path.strip())
        if not os.path.exists(vault_path):
            os.makedirs(vault_path, exist_ok=True)

        if action == "analyze":
            ok, result = run_analysis(vault_path)
            send_message({"success": ok, "path": result} if ok else {"success": False, "error": result})
            sys.exit(0 if ok else 1)

        filename = msg.get("filename")
        content = msg.get("content")
        if not filename or not content:
            send_message({"success": False, "error": "Missing parameters (filename or content)"})
            sys.exit(1)

        send_message({"success": True, "path": write_note(vault_path, filename, content)})
        sys.exit(0)
    except Exception as e:
        send_message({"success": False, "error": str(e)})
        sys.exit(1)


if __name__ == "__main__":
    main()
