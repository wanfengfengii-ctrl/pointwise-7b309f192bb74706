from art.grid import Grid
from closing.reconcile import MatchedSides


def assemble_grid(matched: MatchedSides) -> Grid:
    left, right = matched.left.panel, matched.right.panel
    overlap = left.last_col - right.first_col + 1
    return Grid(tuple(
        left_row + right_row[overlap:]
        for left_row, right_row in zip(left.grid.rows, right.grid.rows, strict=True)
    ))
