"""python -m bench run      run every pre-registered run not yet recorded (live, costs money)
python -m bench report   print the report on a finished matrix (free)
python -m bench plots    draw the published result into bench/results/plots/ (free)"""

import argparse
import sys

from bench.matrix import load_results, run_matrix
from bench.plots import write
from bench.prereg import RESULTS_DIR, load_prereg
from bench.report import build_report


def main(argv=None) -> None:
    ap = argparse.ArgumentParser(prog="python -m bench", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["run", "report", "plots"])
    args = ap.parse_args(argv)
    prereg = load_prereg()
    if args.command == "run":
        run_matrix(prereg)
    elif args.command == "plots":
        (result_file,) = RESULTS_DIR.glob("*.md")
        report = build_report(load_results(RESULTS_DIR, prereg), prereg)
        for path in write(report, result_file, RESULTS_DIR / "plots"):
            print(path)
    else:
        sys.stdout.buffer.write(build_report(load_results(RESULTS_DIR, prereg), prereg).render().encode("utf-8"))


if __name__ == "__main__":
    main()
