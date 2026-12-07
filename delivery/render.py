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

    def to_payload(self):
        return {
            'wall_id': self.wall_id, 'side': self.side, 'geometry': self.geometry.to_payload(),
            'first_col': self.first_col, 'last_col': self.last_col,
            'rows': list(self.grid.rows), 'sources': dict(self.sources),
        }

    @classmethod
    def from_payload(cls, data):
        return cls(data['wall_id'], data['side'], WallGeometry.from_payload(data['geometry']),
                   data['first_col'], data['last_col'], parse_grid(data['rows']), data['sources'])


def render_side(wall_id, side, geometry, grid, sources):
    first, last = side_columns(geometry, side)
    panel_grid = Grid(tuple(row[first - 1:last] for row in grid.rows))
    present_sources = {region: sources[region] for region in ('seam', side)
                       if region in geometry.regions}
    return DeliveredSide(wall_id, side, geometry, first, last, panel_grid, present_sources)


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
