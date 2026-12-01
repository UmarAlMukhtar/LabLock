"""Run with python -m agent.smoke after provisioning the managed harness."""

import json

from agent.runtime import HarnessUnavailable, chat


def main():
    try:
        result = chat(
            "Say in one sentence what you help students do. Do not call any tools.",
            "lablock-smoke",
            lambda name, args: {"ok": False, "message": "The smoke probe performs no writes."},
        )
    except HarnessUnavailable as error:
        raise SystemExit(str(error)) from error
    if result["tools"]:
        raise SystemExit("The harness unexpectedly attempted a tool call.")
    print(json.dumps(result))


if __name__ == "__main__":
    main()
