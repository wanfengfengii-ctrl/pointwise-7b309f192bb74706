from art.geometry import WallGeometry


RegionSources = dict[str, str]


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
