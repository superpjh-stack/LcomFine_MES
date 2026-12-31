"""Read canonical JSON lines from a verified machine adapter's standard output."""
import argparse
import sys

from lcomfine.app import presses
from lcomfine.app.equipment_collector import decode_json_line
from lcomfine.app.settings import load_dotenv
from lcomfine.db import conn


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--source",required=True,choices=["maker","encoder","sensor","qc"])
    args=parser.parse_args()
    load_dotenv()
    rejected=0
    for n,line in enumerate(sys.stdin.buffer,1):
        try:
            frame=decode_json_line(line)
            with conn.tx() as cur:
                saved=presses.ingest(cur,frame,args.source,"collector:"+args.source)
            print(n,"inserted" if saved else "duplicate",flush=True)
        except ValueError as exc:
            rejected+=1
            print(n,"rejected",exc,file=sys.stderr,flush=True)
    return int(bool(rejected))


if __name__=="__main__":
    raise SystemExit(main())
