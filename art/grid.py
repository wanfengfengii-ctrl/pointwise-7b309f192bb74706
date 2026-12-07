from dataclasses import dataclass

from wire import Problem


@dataclass(frozen=True)
class Grid:
    rows: tuple[str, ...]

    @property
    def height(self):
        return len(self.rows)

    @property
    def width(self):
        return len(self.rows[0])


def parse_grid(rows):
    if (not isinstance(rows, (list, tuple)) or not rows
            or any(not isinstance(row, str) for row in rows)):
        raise Problem(400, 'INVALID_GRID', 'rows must be a nonempty list of strings')
    width = len(rows[0])
    if not width or any(len(row) != width for row in rows):
        raise Problem(400, 'INVALID_GRID', 'grid rows must have the same positive width')
    return Grid(tuple(rows))


def read_cell(grid, row, col):
    if (type(row) is not int or type(col) is not int
            or not (1 <= row <= grid.height and 1 <= col <= grid.width)):
        raise Problem(400, 'CELL_OUT_OF_BOUNDS', 'cell is outside the wall')
    return grid.rows[row - 1][col - 1]


def replace_cells(grid, replacements):
    rows = [list(row) for row in grid.rows]
    for (row, col), value in replacements.items():
        read_cell(grid, row, col)
        if not isinstance(value, str) or len(value) != 1:
            raise Problem(400, 'INVALID_CELL', 'each replacement must be one character')
        rows[row - 1][col - 1] = value
    return Grid(tuple(''.join(row) for row in rows))
