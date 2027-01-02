"""Read the ten experimental tables of the 2013 cloth friction supplement.

Pass a local research copy of the supplementary PDF from the authors:
https://wanghmin.github.io/publication/chen-2013-mfa/Chen-2013-MFA_supp.pdf
The data is never fetched or exported. No license to redistribute is assumed.
This reader is intentionally edition-specific. See README for dependencies.
"""
from hashlib import sha256
import re

import numpy as np

from study_trace import require


DIGEST = "a135ae67cfe48ec26a4d011f322636d4814879ad1316ef42f2beee07aa45b47c"
ANGLES = (0, 45, 90)
SURFACES = 5
FABRICS = 10


def extract(table, page_number):
    """Locate the 45 degree rows by cell labels. Other rows are optional in load tests."""
    require(table[0][0] == "ClothMaterial" and table[0][5] == "Angle", "Unexpected header")
    header = table[1][7:-1]
    fixed = page_number % 2 == 1
    if fixed:
        require(header == ["1", "2", "3", "Mean", "Std.Dev."], "Wrong trial header")
    else:
        require("50g" in header and "100g" in header, "Wrong load header")
    pairs = table[2:]
    names = []
    values = []
    for row in pairs:
        name = "".join(v for v in row[:5] if v)
        if name and "(" not in name:
            names.append(name)
    require(len(set(names)) == len(names) == FABRICS and len(pairs) % 2 == 0, "Missing sample")
    fabric = -1
    for s, mu in zip(pairs[::2], pairs[1::2]):
        require(s[6] == "s" and mu[6] == "µ" and s[5].endswith("◦"), "Unexpected unit")
        angle = int(s[5][:-1])
        require(angle in ANGLES, "Unexpected orientation")
        if fixed:
            if angle == 0:
                fabric += 1
            require((fabric, ANGLES.index(angle)) == divmod(len(values), 3), "Angle ordering")
            indices = [7, 8, 9]
        else:
            if angle != 45:
                continue
            fabric += 1
            indices = [7+header.index("50g")]
        # The cloth label is vertically centered on the 45 degree row.
        if angle == 45:
            require("".join(v for v in s[:5] if v) == names[fabric], "Mismatched specimen")
        values.append(([float(s[i]) for i in indices], [float(mu[i]) for i in indices]))
    require(fabric+1 == FABRICS, "Incomplete fabric set")
    return names, np.asarray(values, dtype=float)


def read_tables(path):
    import pdfplumber
    from pypdf import PdfReader

    require(sha256(path.read_bytes()).hexdigest() == DIGEST, "Unexpected edition of the supplement")
    printed = np.empty((FABRICS, SURFACES, 3, 3))
    measured = np.empty_like(printed)
    cart = np.empty(SURFACES)
    load = np.empty_like(cart)
    sweep = np.empty((FABRICS, SURFACES))
    sensor = np.empty_like(sweep)
    pdf = PdfReader(path)
    fabrics = None
    with pdfplumber.open(path) as doc:
        require(len(doc.pages) == len(pdf.pages) == 11, "Expected ten experimental tables")
        for number in range(1, 11):
            group = (number-1)//2
            page = doc.pages[number].dedupe_chars()
            table, = page.extract_tables()
            # Independently check every printed signal, coefficient, mean and deviation.
            digits = r"[0-9]\.[0-9]{3,}"
            layout = pdf.pages[number].extract_text(extraction_mode="layout")
            actual = re.findall(digits, layout)
            cells = [x for row in table[2:] for x in row[7:] if x and re.fullmatch(digits, x)]
            require(actual == cells, "Independent PDF readings differ for table "+str(number))
            description = page.extract_text(x_tolerance=1, y_tolerance=2).splitlines()[-1]
            require(description.startswith("Table "+str(number)+":"), "Wrong page order")
            masses = [float(m) for m in re.findall(r"([0-9]+\.[0-9]+)g", description)]
            names, values = extract(table, number)
            if fabrics is None:
                fabrics = names
            require(fabrics == names, "Cloth order changed")
            if number % 2:
                cart[group], load[group] = masses
                measured[:, group] = values[:, 0].reshape(FABRICS, 3, 3)
                printed[:, group] = values[:, 1].reshape(FABRICS, 3, 3)
            else:
                require(masses == [cart[group]], "Cart masses disagree")
                sensor[:, group] = values[:, 0, 0]
                sweep[:, group] = values[:, 1, 0]
    return measured, printed, cart, load, sensor, sweep


def calibrated(signal, coefficient, total_grams):
    # Formula 1 on the opening page. Check the printed precision of both
    # observations. Do not assign additional precision to the measurements.
    scale = 200./(2.488*total_grams)
    calculated = signal*scale
    limit = .0005*(1+scale)
    gap = np.abs(calculated-coefficient)
    return calculated, gap, gap <= limit+1.e-12
