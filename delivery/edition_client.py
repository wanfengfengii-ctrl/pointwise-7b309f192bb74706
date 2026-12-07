from dataclasses import dataclass
from http.client import HTTPException

from art.geometry import WallGeometry
from art.grid import Grid, parse_grid
from wire import Problem, request_json, resource


@dataclass(frozen=True)
class PublishedSnapshot:
    wall_id: str
    edition_id: str
    grid: Grid
    geometry: WallGeometry
    sources: dict[str, str]
    column_sources: dict[str, str] | None = None

    @classmethod
    def from_payload(cls, data):
        geometry = WallGeometry.from_payload(data['geometry'])
        grid = parse_grid(data['rows'])
        sources = data['sources']
        if (grid.width, grid.height) != (geometry.width, geometry.height):
            raise ValueError('edition grid does not match its wall geometry')
        if not isinstance(sources, dict) or set(sources) != set(geometry.regions):
            raise ValueError('edition sources do not match its regions')
        column_sources = data.get('column_sources')
        if column_sources is not None:
            if not isinstance(column_sources, dict) or len(column_sources) != geometry.width:
                raise ValueError('edition column sources do not match its columns')
            expected = {str(column) for column in range(1, geometry.width + 1)}
            if set(column_sources) != expected:
                raise ValueError('edition column sources do not match its columns')
        return cls(data['wall_id'], data['edition_id'], grid, geometry, sources, column_sources)


@dataclass(frozen=True)
class GrantedBasis:
    permit_id: int
    snapshot: PublishedSnapshot


def _pending(wall_id):
    return Problem(202, 'PENDING', 'formal delivery basis cannot be confirmed', wall_id=wall_id)


def _edition_reply(edition_url, route, wall_id, body=None):
    try:
        status, data = request_json(edition_url, route, body, timeout=5)
    except (OSError, HTTPException, ValueError) as error:
        raise _pending(wall_id) from error
    if status == 202 or status >= 500:
        raise _pending(wall_id)
    if status != 200:
        raise Problem(status, data['error'], data['message'])
    return data


def _snapshot(data, wall_id):
    try:
        result = PublishedSnapshot.from_payload(data)
        if result.wall_id != wall_id:
            raise ValueError('edition returned a different wall')
        return result
    except (KeyError, ValueError, Problem, TypeError) as error:
        raise _pending(wall_id) from error


def get_published_snapshot(edition_url, wall_id):
    data = _edition_reply(edition_url, resource('/handoff/basis', wall_id), wall_id)
    return _snapshot(data, wall_id)


def acquire_published_basis(edition_url, wall_id, sample_id, side, needs_seam, frozen_columns=()):
    data = _edition_reply(edition_url, '/handoff/permits', wall_id, {
        'wall_id': wall_id, 'sample_id': sample_id, 'side': side,
        'needs_seam': needs_seam, 'frozen_columns': list(frozen_columns),
    })
    permit_id = data.get('permit_id')
    if type(permit_id) is not int or permit_id < 1 or 'basis' not in data:
        raise _pending(wall_id)
    return GrantedBasis(permit_id, _snapshot(data['basis'], wall_id))
