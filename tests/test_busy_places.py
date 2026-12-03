"""Busy now (v25 Task 2): a point lands on its nearest block within 60 m and inside configured
areas. Made-up places."""

from demo_server.busy import BusyArea, areas_at, nearest_block

BLOCKS = {
    "kirkwood_400": (((-86.5310, 39.16655), (-86.5280, 39.16655)),),
    "third_400": (((-86.5310, 39.16450), (-86.5280, 39.16450)),),
}
STADIUM = BusyArea("stadium", "Made-up Stadium", center=(39.1810, -86.5250), radius_m=300)
STRIP = BusyArea(
    "strip",
    "Made-up strip",
    polygon=((39.1660, -86.5320), (39.1672, -86.5320), (39.1672, -86.5270), (39.1660, -86.5270)),
)


def test_a_point_lands_on_the_nearest_block_within_60_metres() -> None:
    assert nearest_block(BLOCKS, 39.16660, -86.5295) == "kirkwood_400"  # about 5 m away
    assert nearest_block(BLOCKS, 39.16455, -86.5295) == "third_400"
    assert nearest_block(BLOCKS, 39.17000, -86.5295) is None  # about 380 m from both


def test_areas_by_polygon_and_by_circle() -> None:
    assert areas_at([STADIUM, STRIP], 39.1665, -86.5295) == ["strip"]
    assert areas_at([STADIUM, STRIP], 39.1812, -86.5248) == ["stadium"]
    assert areas_at([STADIUM, STRIP], 39.1700, -86.5100) == []
