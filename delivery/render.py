from dataclasses import dataclass

from art.geometry import WallGeometry, side_columns
from art.grid import Grid, parse_grid


@dataclass(frozen=True)
class DeliveredSide:
    wall_id: str
    side: str
    geometry: WallGeometry
    first_col: int
    last_col: int
    grid: Grid
    sources: dict[str, str]
    column_sources: dict[str, str] | None = None

    def to_payload(self):
        payload = {
            'wall_id': self.wall_id, 'side': self.side, 'geometry': self.geometry.to_payload(),
            'first_col': self.first_col, 'last_col': self.last_col,
            'rows': list(self.grid.rows), 'sources': dict(self.sources),
        }
        if self.column_sources is not None:
            payload['column_sources'] = dict(self.column_sources)
        return payload

    @classmethod
    def from_payload(cls, data):
        return cls(data['wall_id'], data['side'], WallGeometry.from_payload(data['geometry']),
                   data['first_col'], data['last_col'], parse_grid(data['rows']), data['sources'],
                   data.get('column_sources'))


def render_side(wall_id, side, geometry, grid, sources, column_sources=None):
    first, last = side_columns(geometry, side)
    panel_grid = Grid(tuple(row[first - 1:last] for row in grid.rows))
    present_sources = {region: sources[region] for region in ('seam', side)
                       if region in geometry.regions}
    panel_columns = None
    if column_sources is not None:
        panel_columns = {
            str(column): column_sources[str(column)] for column in range(first, last + 1)
        }
    return DeliveredSide(wall_id, side, geometry, first, last, panel_grid,
                         present_sources, panel_columns)


def preserve_delivered_seam(grid, sources, first_panel):
    geometry = first_panel.geometry
    start = geometry.seam_start - 1
    end = geometry.seam_end
    relative_start = geometry.seam_start - first_panel.first_col
    relative_end = relative_start + end - start
    rows = tuple(
        current[:start] + original[relative_start:relative_end] + current[end:]
        for current, original in zip(grid.rows, first_panel.grid.rows, strict=True)
    )
    return Grid(rows), {**sources, 'seam': first_panel.sources['seam']}


def preserve_delivered_seam_columns(grid, column_sources, first_panel):
    """Freeze the seam cells of a column-style panel onto an earlier delivery's paper."""
    geometry = first_panel.geometry
    start = geometry.seam_start - 1
    end = geometry.seam_end
    relative_start = geometry.seam_start - first_panel.first_col
    relative_end = relative_start + end - start
    rows = tuple(
        current[:start] + original[relative_start:relative_end] + current[end:]
        for current, original in zip(grid.rows, first_panel.grid.rows, strict=True)
    )
    frozen_seam = set(range(geometry.seam_start, geometry.seam_end + 1))
    preserved = {}
    for column, source in column_sources.items():
        global_column = int(column)
        if global_column in frozen_seam:
            preserved[column] = first_panel.sources['seam']
        else:
            preserved[column] = source
    return Grid(rows), preserved
