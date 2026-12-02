"""Install a user LaunchAgent for the isolated home-server prototype."""
import argparse
from pathlib import Path
import os
import plistlib
import subprocess
import sys

LABEL = "com.trumpstoptips.prototype"
ROOT = Path(__file__).resolve().parent.parent


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--state-dir", type=Path, required=True)
    parser.add_argument("--collector", choices=("rss", "browser"), default="rss")
    args = parser.parse_args()
    if sys.platform != "darwin" or not args.state_dir.is_absolute():
        parser.error("Requires macOS and an absolute state directory")
    browser = args.collector == "browser"
    label = "com.trumpstoptips.truth-browser" if browser else LABEL
    module = "watch.browser_job" if browser else "watch.local_job"
    interval = 300 if browser else 60
    agent = Path.home() / "Library" / "LaunchAgents" / f"{label}.plist"
    if agent.exists():
        parser.error(f"Refusing to overwrite existing agent: {agent}")
    state = args.state_dir
    state.mkdir(parents=True, exist_ok=True)
    agent.parent.mkdir(parents=True, exist_ok=True)
    data = {
        "Label": label,
        "ProgramArguments": [sys.executable, "-u", "-m", module,
                             "--state-dir", str(state)],
        "WorkingDirectory": str(ROOT),
        "StartInterval": interval,
        "RunAtLoad": True,
        "ProcessType": "Background",
        "StandardOutPath": str(state / "launchd.out.log"),
        "StandardErrorPath": str(state / "launchd.err.log"),
        "EnvironmentVariables": {"PYTHONUNBUFFERED": "1",
                                 "PATH": "/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"},
    }
    with agent.open("xb") as stream:
        plistlib.dump(data, stream)
    subprocess.run(["/bin/launchctl", "bootstrap", f"gui/{os.getuid()}", str(agent)], check=True)
    note = ("publishes journals to Atlas when mongo.env is present" if not browser
            else "shadow direct-read collector; no publishing")
    print(f"Installed {agent}\nState: {state}\nCollector: {args.collector}; interval: {interval}s; {note}.")


if __name__ == "__main__":
    main()
