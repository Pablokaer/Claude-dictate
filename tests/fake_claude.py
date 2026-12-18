#!/usr/bin/env python3
"""A stand-in for the `claude` CLI used by the tests.

Behaviour is controlled with environment variables:
  FAKE_CLAUDE_INIT_DELAY   seconds to "start up" before reading stdin (default 0)
  FAKE_CLAUDE_REJECT       an option to reject with "error: unknown option '<opt>'"
  FAKE_CLAUDE_LOG          file to append the received argv (JSON) to
  FAKE_CLAUDE_ERROR        if set, answer with an is_error result carrying this text
"""

import json
import os
import sys
import time

args = sys.argv[1:]
if os.environ.get("FAKE_CLAUDE_LOG"):
    with open(os.environ["FAKE_CLAUDE_LOG"], "a", encoding="utf-8") as fh:
        fh.write(json.dumps(args) + "\n")

reject = os.environ.get("FAKE_CLAUDE_REJECT")
if reject and reject in args:
    print(f"error: unknown option '{reject}'", file=sys.stderr)
    sys.exit(1)

time.sleep(float(os.environ.get("FAKE_CLAUDE_INIT_DELAY", "0")))


def answer(text: str) -> str:
    return "Clean: " + text.replace("<transcript>", "").replace("</transcript>", "").strip()


stream_in = "--input-format" in args and args[args.index("--input-format") + 1] == "stream-json"
if stream_in:
    print(json.dumps({"type": "system", "subtype": "init", "model": "fake"}), flush=True)
    for line in sys.stdin:
        msg = json.loads(line)
        content = msg["message"]["content"]
        if os.environ.get("FAKE_CLAUDE_ERROR"):
            print(json.dumps({"type": "result", "subtype": "success", "is_error": True,
                              "result": os.environ["FAKE_CLAUDE_ERROR"]}), flush=True)
            continue
        print(json.dumps({"type": "assistant", "message": {"content": [{"type": "text", "text": "..."}]}}),
              flush=True)
        print(json.dumps({"type": "result", "subtype": "success", "is_error": False,
                          "result": answer(content)}), flush=True)
else:
    print(answer(sys.stdin.read()))
