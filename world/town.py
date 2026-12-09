"""
world/town.py - sets up the starting town.
"""
from contracts.schemas import success
from world.config import economy as e
from world.ledger import SOURCE


def seed_town(ledger):
    """Open one account per role and give each the starting cash, paid from the source.
    Returns a ToolResult. If anything fails, it stops and returns that error."""
    for role in e.ROLES:
        name = role["key"]

        opened = ledger.open_account(name)
        if not opened.ok:
            return opened

        paid = ledger.transfer(SOURCE, name, e.STARTING_CASH, 0, "starting cash")
        if not paid.ok:
            return paid

    return success("town seeded", agents=len(e.ROLES))


# ---------- E5: the town layout as data (no movement) ----------
# The map is a grid. Roads run along every third row and column, so each
# 2 x 2 "lot" between roads holds one big building or up to four small ones.
# x, y = top-left cell, w, d = size in cells, floors = height on the map.
GRID_WIDTH = 13
GRID_DEPTH = 10

BUILDINGS = [
    # Apartments: 22 units, 11 per landlord.
    {"id": "block_a", "kind": "apartment", "name": "Noor Haveli (A)", "x": 1, "y": 1, "w": 2, "d": 2, "floors": 6, "owner": "landlord_1", "units": [1, 2, 3, 4, 5, 6]},
    {"id": "block_b", "kind": "apartment", "name": "Noor Haveli (B)", "x": 4, "y": 1, "w": 2, "d": 2, "floors": 5, "owner": "landlord_1", "units": [7, 8, 9, 10, 11]},
    {"id": "block_c", "kind": "apartment", "name": "Gulshan Haveli (C)", "x": 1, "y": 4, "w": 2, "d": 2, "floors": 6, "owner": "landlord_2", "units": [12, 13, 14, 15, 16, 17]},
    {"id": "block_d", "kind": "apartment", "name": "Gulshan Haveli (D)", "x": 4, "y": 4, "w": 2, "d": 2, "floors": 5, "owner": "landlord_2", "units": [18, 19, 20, 21, 22]},
    # The five shops.
    {"id": "grocery", "kind": "shop", "name": "Kiryana store (grocery)", "x": 7, "y": 1, "w": 1, "d": 1, "floors": 1, "owner": "grocery_owner"},
    {"id": "bakery", "kind": "shop", "name": "Tandoor and bakery", "x": 8, "y": 1, "w": 1, "d": 1, "floors": 1, "owner": "bakery_owner"},
    {"id": "tea_stall", "kind": "shop", "name": "Chai dhaba (tea stall)", "x": 7, "y": 2, "w": 1, "d": 1, "floors": 1, "owner": "tea_stall_owner"},
    {"id": "hardware", "kind": "shop", "name": "Lohar and mistri (hardware)", "x": 8, "y": 2, "w": 1, "d": 1, "floors": 1, "owner": "hardware_owner"},
    {"id": "pharmacy", "kind": "shop", "name": "Dawakhana (pharmacy)", "x": 10, "y": 1, "w": 1, "d": 1, "floors": 2, "owner": "pharmacist"},
    # Public places.
    {"id": "police", "kind": "police", "name": "Thana (police post)", "x": 11, "y": 1, "w": 1, "d": 1, "floors": 2, "owner": None},
    {"id": "park", "kind": "park", "name": "Chaupal (village square)", "x": 10, "y": 2, "w": 2, "d": 1, "floors": 0, "owner": None},
    {"id": "clinic", "kind": "clinic", "name": "Dispensary (clinic)", "x": 7, "y": 4, "w": 2, "d": 2, "floors": 3, "owner": None},
    {"id": "school", "kind": "school", "name": "Village school", "x": 10, "y": 4, "w": 2, "d": 2, "floors": 2, "owner": None},
    {"id": "factory", "kind": "factory", "name": "Bhatta (brick kiln)", "x": 7, "y": 7, "w": 2, "d": 2, "floors": 2, "owner": None},
    {"id": "garden", "kind": "park", "name": "Khet and kuan (fields and well)", "x": 10, "y": 7, "w": 2, "d": 2, "floors": 0, "owner": None},
]
# Eight houses, two lots of four. The town owns the empty ones (sold at HOUSE_DEFAULT_PRICE in v1).
for _i in range(8):
    _lot_x = 1 if _i < 4 else 4
    BUILDINGS.append({
        "id": f"house_{_i + 1}", "kind": "house", "name": f"Kacha ghar {_i + 1}",
        "x": _lot_x + (_i % 2), "y": 7 + ((_i % 4) // 2), "w": 1, "d": 1, "floors": 1,
        "owner": {0: "landlord_1", 1: "landlord_2"}.get(_i, "town"),
    })

# Where each role spends the working day (only for the map).
WORKPLACE = {
    "grocery_owner": "grocery", "bakery_owner": "bakery", "hardware_owner": "hardware",
    "pharmacist": "pharmacy", "tea_stall_owner": "tea_stall",
    "landlord_1": "block_a", "landlord_2": "block_c",
    "police_officer": "police", "doctor": "clinic", "nurse": "clinic", "teacher": "school",
    "accountant": "factory", "factory_worker_1": "factory", "factory_worker_2": "factory",
    "factory_worker_3": "factory", "day_laborer": "factory", "domestic_helper": "house_1",
    "security_guard": "factory", "student": "school", "pensioner": "park",
}


def building_of_unit(unit):
    for b in BUILDINGS:
        if unit in b.get("units", []):
            return b
    return None


def starting_homes():
    """Landlords live in their own houses. Everyone else rents an apartment,
    nine tenants per landlord. Returns {role_key: home dict}."""
    homes = {}
    l1_units = iter([1, 2, 3, 4, 5, 6, 7, 8, 9])
    l2_units = iter([12, 13, 14, 15, 16, 17, 18, 19, 20])
    tenants = [r["key"] for r in e.ROLES if r["income_type"] != "rent"]
    for i, key in enumerate(tenants):
        unit = next(l1_units) if i % 2 == 0 else next(l2_units)
        b = building_of_unit(unit)
        homes[key] = {
            "home_type": "apartment", "building_id": b["id"], "unit": unit,
            "owner": b["owner"], "weekly_rent_cents": e.APARTMENT_WEEKLY_RENT,
            "condition": float(e.CONDITION_START),
        }
    for key, house in (("landlord_1", "house_1"), ("landlord_2", "house_2")):
        homes[key] = {
            "home_type": "house", "building_id": house, "unit": None, "owner": key,
            "weekly_rent_cents": 0, "condition": float(e.CONDITION_START),
        }
    return homes
