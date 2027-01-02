"""Offline CTest entry point for the optional cloth research suite."""
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest


def main(build):
    try:
        import numpy
    except ModuleNotFoundError as exc:
        if exc.name != "numpy":
            raise
        print("Install NumPy for the cloth study validation")
        return 77
    if sys.version_info < (3, 9):
        print("The study decoders require Python 3.9 or newer")
        return 77
    from check_layer_order import check_all
    from check_seams import suite
    from seam_metrics import calibrate

    tests = unittest.defaultTestLoader.discover(str(Path(__file__).resolve().parent))
    if not unittest.TextTestRunner().run(tests).wasSuccessful():
        return 1
    with TemporaryDirectory(prefix="PyrrhaStudy-") as tmp:
        out = Path(tmp)
        orders, _ = check_all(build, out/"layers")
        links = suite(build, out/"seams")
        print(len(orders), "layer cases,", len(links), "seam cases,", len(calibrate()), "fold controls")
    return 0


if __name__ == "__main__":
    sys.exit(main(Path(sys.argv[1]).resolve()))
