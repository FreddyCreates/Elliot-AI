"""Create/review a real numeric workflow; --approve explicitly runs the plan."""
import argparse
import json
import os
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from elliot.studio.client import ElliotClient

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("use_case", help="Catalog id, for example latency-slo")
parser.add_argument("input", type=Path, help="JSON object containing your measurements")
parser.add_argument("--url", default="http://127.0.0.1:8000/studio/")
parser.add_argument("--approve", action="store_true", help="Approve and execute this exact generated native workflow")
parser.add_argument("--proof", type=Path, default=Path("mission-proof.json"))
args = parser.parse_args()
inputs = json.loads(args.input.read_text())
with ElliotClient(args.url, os.environ["ELLIOT_API_KEY"]) as client:
    mission = client.create_use_case(args.use_case, **inputs)
    print(json.dumps({"id": mission["id"], "spec_sha256": mission["spec_sha256"], "spec": mission["spec"]}, indent=2))
    if args.approve:
        client.approve(mission["id"], mission["spec_sha256"])
        mission = client.run_approved(mission["id"])
        if mission["state"] != "completed":
            raise SystemExit("Mission stopped with state " + mission["state"])
        args.proof.write_text(json.dumps(client.proof(mission["id"]), indent=2) + "\n")
        print("Completed; signed proof saved to", args.proof)
    else:
        print("Awaiting approval. Review in Studio, or repeat with --approve for a new reviewed run.")
