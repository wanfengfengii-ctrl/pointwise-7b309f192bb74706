from dataclasses import dataclass

from wire import Problem, positive_int


SIDES = ('left', 'right')
REGIONS = ('left', 'seam', 'right')


@dataclass(frozen=True)
class WallGeometry:
    width: int
    height: int
    seam_start: int
    seam_end: int

    @property
    def regions(self):
        present = {'seam'}
        if self.seam_start > 1:
            present.add('left')
        if self.seam_end < self.width:
            present.add('right')
        return tuple(region for region in REGIONS if region in present)

    def to_payload(self):
        return {'width': self.width, 'height': self.height,
                'seam': [self.seam_start, self.seam_end]}

    @classmethod
    def from_payload(cls, data):
        return make_geometry(data['width'], data['height'], data['seam'])


def make_geometry(width, height, seam):
    positive_int(width, 'width')
    positive_int(height, 'height')
    if (not isinstance(seam, (list, tuple)) or len(seam) != 2
            or any(type(col) is not int for col in seam)):
        raise Problem(400, 'INVALID_SEAM', 'seam must contain two integer column bounds')
    start, end = seam
    if not 1 <= start <= end <= width:
        raise Problem(400, 'INVALID_SEAM', 'seam must be an inclusive interval inside the wall')
    return WallGeometry(width, height, start, end)


def classify_cell(geometry, row, col):
    if (type(row) is not int or type(col) is not int
            or not (1 <= row <= geometry.height and 1 <= col <= geometry.width)):
        raise Problem(400, 'CELL_OUT_OF_BOUNDS', 'cell is outside the wall')
    if col < geometry.seam_start:
        return 'left'
    if col > geometry.seam_end:
        return 'right'
    return 'seam'


def side_columns(geometry, side):
    if side == 'left':
        return 1, geometry.seam_end
    if side == 'right':
        return geometry.seam_start, geometry.width
    raise Problem(400, 'INVALID_SIDE', 'side must be left or right')
