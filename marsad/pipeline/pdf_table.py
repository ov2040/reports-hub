"""Geometry-based extraction of a numeric yearbook table + arithmetic self-validation.

Columns are anchored on the x-centres of the 'Total' row numbers; rows are clustered by y.
Validation uses identities the table itself implies (e.g. M+F=T, Omani+Expat=Grand total, rows sum to Total row).
"""
import re
import pdfplumber

NUM = re.compile(r"^[\d,]+(\.\d+)?$")


def extract_numeric_grid(page, ncols, y_min=0, ytol=7):
    words = [w for w in page.extract_words() if NUM.match(w["text"]) and w["top"] > y_min]
    # anchor: the lowest row with exactly-or-more ncols large numbers
    by_y = {}
    for w in words:
        by_y.setdefault(round(w["top"]), []).append(w)
    ys = sorted(by_y)
    anchor = None
    for y in reversed(ys):
        cand = [w for yy in ys if abs(yy - y) <= ytol for w in by_y[yy]]
        big = [w for w in cand if len(w["text"].replace(",", "")) >= 4]
        if len(big) >= ncols:
            anchor = sorted(big, key=lambda w: w["x0"])[-ncols:] if len(big) > ncols else sorted(big, key=lambda w: w["x0"])
            break
    centers = [(w["x0"] + w["x1"]) / 2 for w in anchor]
    half = min(b - a for a, b in zip(centers, centers[1:])) / 2
    # assign words to columns
    cells = []
    for w in words:
        cx = (w["x0"] + w["x1"]) / 2
        j = min(range(ncols), key=lambda k: abs(centers[k] - cx))
        if abs(centers[j] - cx) < half * 0.9:
            cells.append((w["top"], j, float(w["text"].replace(",", ""))))
    # cluster rows by y
    cells.sort()
    rows, cur, last = [], {}, None
    for y, j, v in cells:
        if last is not None and y - last > ytol and cur:
            rows.append(cur)
            cur = {}
        cur.setdefault("_y", y)
        cur[j] = v
        last = y
    if cur:
        rows.append(cur)
    grid = [[r.get(j) for j in range(ncols)] for r in rows]
    ys = [r["_y"] for r in rows]
    return grid, ys


def validate(grid, groups, total_of_groups, body_rows, total_row):
    """groups: list of (M,F,T) column index triples. total_of_groups: (group indices summed, grand group index)."""
    checks = []
    for r_i, row in enumerate(grid):
        for (m, f, t) in groups:
            if None not in (row[m], row[f], row[t]):
                checks.append(("M+F=T", r_i, abs(row[m] + row[f] - row[t]) < 1.5))
        parts, grand = total_of_groups
        for k in range(3):
            vals = [row[groups[g][k]] for g in parts]
            gv = row[groups[grand][k]]
            if None not in vals and gv is not None:
                checks.append(("Omani+Expat=Grand", r_i, abs(sum(vals) - gv) < 1.5))
    for j in range(len(grid[0])):
        col = [grid[i][j] for i in body_rows]
        if None not in col and grid[total_row][j] is not None:
            checks.append(("rows=Total", j, abs(sum(col) - grid[total_row][j]) < 1.5))
    return checks
