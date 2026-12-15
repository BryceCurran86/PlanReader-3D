from pb_dimension_wall_position_correction import WallPosition, FiguredSpan, solve_wall_positions
from pb_dimension_room_junction_reconstruction import OwnedRing, OwnedRoom, reconstruct_rooms


def fixture():
    walls = [
        WallPosition("left", "x", -90, 0, "p-left", "a-left"),
        WallPosition("right", "x", 1000, 1090, "p-right"),
        WallPosition("top", "y", -90, 0, "p-top"),
        WallPosition("bottom", "y", 1000, 1090, "p-bottom"),
    ]
    span = FiguredSpan("d", "left", "upper", "right", "lower", 1010, "e1", "e2")
    correction = solve_wall_positions(walls, [span], max_shift_mm=25)
    ring = OwnedRing("ring", ((0,0),(1000,0),(1000,1000),(0,1000)),
                     ("top","right","bottom","left"), "r")
    return walls, correction, ring


def test_reconstructs_both_junctions_and_room():
    walls, correction, ring = fixture()
    result = reconstruct_rooms(walls, correction, [OwnedRoom("room", ring)])
    assert result.status == "CANDIDATE"
    assert result.rooms["room"]["shell_mm"] == ((0,0),(1010,0),(1010,1000),(0,1000))
    assert result.wall_positions_mm["right"] == (1010,1100)


def test_unowned_opening_edge_abstains_atomically():
    from dataclasses import replace
    walls, correction, ring = fixture()
    ring = replace(ring, edge_wall_ids=("top","opening","bottom","left"))
    result = reconstruct_rooms(walls, correction, [OwnedRoom("room",ring)])
    assert result.status == "ABSTAINED"
    assert result.rooms == result.wall_positions_mm == {}


def test_shared_wall_moves_both_adjacent_rooms():
    walls, correction, ring = fixture()
    walls.append(WallPosition("far", "x", 2000,2090,"p-far"))
    second = OwnedRing("ring2", ((1090,0),(2000,0),(2000,1000),(1090,1000)),
                       ("top","far","bottom","right"),"r2")
    result = reconstruct_rooms(walls,correction,[OwnedRoom("one",ring),OwnedRoom("two",second)])
    assert result.status == "CANDIDATE"
    assert result.rooms["one"]["shell_mm"][1][0] == 1010
    assert result.rooms["two"]["shell_mm"][0][0] == 1100


def test_hole_is_preserved():
    walls, correction, ring = fixture()
    walls.extend([WallPosition("il","x",190,200,"il"),
                  WallPosition("ir","x",300,310,"ir"),
                  WallPosition("it","y",190,200,"it"),
                  WallPosition("ib","y",300,310,"ib")])
    hole=OwnedRing("hole",((200,200),(300,200),(300,300),(200,300)),
                   ("it","ir","ib","il"),"h")
    result=reconstruct_rooms(walls,correction,[OwnedRoom("room",ring,(hole,))])
    assert result.status == "CANDIDATE"
    assert result.rooms["room"]["holes_mm"] == (hole.vertices_mm,)
