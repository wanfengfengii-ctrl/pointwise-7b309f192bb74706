from art.geometry import WallGeometry


RegionSources = dict[str, str]
ColumnSources = dict[str, str]


def derive_region_sources(geometry: WallGeometry, previous: RegionSources | None,
                          affected_regions, edition_id: str) -> RegionSources:
    affected = set(affected_regions)
    sources = {}
    for region in geometry.regions:
        if previous is None or region in affected:
            sources[region] = edition_id
        else:
            sources[region] = previous[region]
    return sources


def _region_of(geometry: WallGeometry, column: int) -> str:
    if column < geometry.seam_start:
        return 'left'
    if column > geometry.seam_end:
        return 'right'
    return 'seam'


def derive_layout_column_sources(geometry: WallGeometry, region_sources: RegionSources) -> ColumnSources:
    """Each column of the relocated edition inherits the source of its old region."""
    return {
        str(column): region_sources[_region_of(geometry, column)]
        for column in range(1, geometry.width + 1)
    }


def derive_correction_column_sources(previous: ColumnSources, affected_columns,
                                     edition_id: str) -> ColumnSources:
    """Only columns with actual cell changes get the new edition as their source."""
    return {
        column: (edition_id if int(column) in set(affected_columns) else source)
        for column, source in previous.items()
    }
