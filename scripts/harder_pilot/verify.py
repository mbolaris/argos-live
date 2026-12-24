"""Independent deterministic solvers, uniqueness checks, and field scorer."""

from __future__ import annotations

from collections import deque
import itertools
import json
import re
from typing import Any

from .tasks import TASKS, public_tasks

# ------------------------------------------------------------------
# Category 1: Exhaustive / exact solvers for advanced_reasoning
# ------------------------------------------------------------------

def solve_radio_shifts(constraints_variant: str = "standard") -> list[dict[str, Any]]:
    slots = ["00", "06", "12", "18"]
    ops = ["A", "B", "C", "D"]
    sols = []
    for perm in itertools.permutations(ops):
        pos = {op: idx for idx, op in enumerate(perm)}
        if perm[0] == "A" or perm[3] == "A":
            continue
        if not (pos["B"] < pos["C"]):
            continue
        if pos["D"] != pos["A"] + 1:
            continue
        if constraints_variant != "ambiguous" and perm[2] == "C":
            continue
        if constraints_variant != "ambiguous" and perm[3] == "D":
            continue
        sols.append(dict(zip(slots, perm)))
    return sols


def solve_bench_lineup(extra_ira_left_of_gus: bool = True) -> list[dict[str, Any]]:
    names = ["Eli", "Fay", "Gus", "Han", "Ira"]
    sols = []
    for perm in itertools.permutations(names):
        pos = {n: i + 1 for i, n in enumerate(perm)}
        if pos["Fay"] + 1 != pos["Eli"]:
            continue
        if pos["Gus"] not in (1, 5):
            continue
        if abs(pos["Gus"] - pos["Eli"]) == 1:
            continue
        if pos["Han"] != 3:
            continue
        if extra_ira_left_of_gus and not (pos["Ira"] < pos["Gus"]):
            continue
        sols.append({f"bench_{i + 1}": perm[i] for i in range(5)})
    return sols


def solve_dag_torque_wrench() -> list[dict[str, Any]]:
    durs = {"T1": 2, "T2": 3, "T3": 4, "T4": 3, "T5": 2, "T6": 1}
    prereqs = {"T1": (), "T2": ("T1",), "T3": ("T1",), "T4": ("T3",), "T5": ("T2",), "T6": ("T4", "T5")}
    # Exhaustive integer start times in 0..14 with 2 crews and T2->T4 torque wrench order.
    best = None
    best_sols: list[dict[str, Any]] = []
    for s1 in (0,):
        e1 = s1 + durs["T1"]
        for s2 in range(e1, 10):
            e2 = s2 + durs["T2"]
            for s3 in range(e1, 10):
                e3 = s3 + durs["T3"]
                for s4 in range(max(e3, e2), 13):
                    e4 = s4 + durs["T4"]
                    for s5 in range(e2, 13):
                        e5 = s5 + durs["T5"]
                        s6 = max(e4, e5)
                        e6 = s6 + durs["T6"]
                        if best is not None and e6 > best:
                            continue
                        # Verify 2-crew capacity at every integer hour [t, t+1).
                        starts = {"T1": s1, "T2": s2, "T3": s3, "T4": s4, "T5": s5, "T6": s6}
                        ok = True
                        for t in range(e6):
                            active = sum(1 for k, st in starts.items() if st <= t < st + durs[k])
                            if active > 2:
                                ok = False
                                break
                        if not ok:
                            continue
                        cand = {"makespan_h": e6, "t4_start_h": s4, "t6_start_h": s6}
                        if best is None or e6 < best:
                            best = e6
                            best_sols = [cand]
                        elif cand not in best_sols:
                            best_sols.append(cand)
    return best_sols


def solve_valve_witnesses() -> list[dict[str, Any]]:
    valves = ["V1", "V2", "V3", "V4"]
    days = ["Mon", "Tue", "Wed", "Thu"]
    witnesses = ["Mara", "Dev", "Jin", "Omar"]
    sols = []
    for v in valves:
        for d in days:
            claims = {
                "Mara": (v in ("V2", "V4"), d in ("Mon", "Tue")),
                "Dev": (v != "V2", d == "Wed"),
                "Jin": (v in ("V3", "V4"), d != "Thu"),
                "Omar": (v in ("V1", "V2"), d in ("Mon", "Thu")),
            }
            if any(a != b for a, b in claims.values()):
                continue
            truth = sorted(w for w in witnesses if claims[w][0])
            if len(truth) == 2:
                sols.append({"valve": v, "day": d, "truth_tellers": truth})
    return sols


def solve_relay_coloring() -> list[dict[str, Any]]:
    towers = ["North", "East", "South", "West", "Hub"]
    freqs = ["F1", "F2", "F3"]
    edges = [
        ("Hub", "North"), ("Hub", "East"), ("Hub", "South"), ("Hub", "West"),
        ("North", "East"), ("East", "South"), ("South", "West"),
    ]
    sols = []
    for vals in itertools.product(freqs, repeat=len(towers)):
        m = dict(zip(towers, vals))
        if m["Hub"] != "F1" or m["North"] != "F2":
            continue
        if m["West"] == m["North"]:
            continue
        if any(m[a] == m[b] for a, b in edges):
            continue
        if list(vals).count("F2") != 2 or list(vals).count("F3") != 2 or list(vals).count("F1") != 1:
            continue
        sols.append(m)
    return sols


def solve_river_skiff() -> list[dict[str, Any]]:
    items = {"Battery": 35, "Bleach": 20, "Grain": 25, "Pump": 40}
    names = tuple(sorted(items))
    all_mask = (1 << len(names)) - 1

    def safe_bank(mask: int) -> bool:
        present = {names[i] for i in range(len(names)) if (mask >> i) & 1}
        if "Bleach" in present and "Grain" in present:
            return False
        if "Battery" in present and "Bleach" in present:
            return False
        return True

    def cargo_options(side_mask: int) -> list[int]:
        idxs = [i for i in range(len(names)) if (side_mask >> i) & 1]
        opts = [0]
        for r in (1, 2):
            for comb in itertools.combinations(idxs, r):
                wt = sum(items[names[i]] for i in comb)
                if wt <= 55:
                    cm = 0
                    for i in comb:
                        cm |= 1 << i
                    opts.append(cm)
        return opts

    # BFS over (east_mask, boat_east: 0/1) tracking all minimum-length paths.
    start = (0, 0)
    goal = (all_mask, 1)
    q: deque[tuple[tuple[int, int], list[list[str]]]] = deque([(start, [])])
    best_dist: dict[tuple[int, int], int] = {start: 0}
    goal_dist: int | None = None
    paths: list[list[list[str]]] = []

    while q:
        (east_mask, boat_east), path = q.popleft()
        d = len(path)
        if goal_dist is not None and d > goal_dist:
            break
        if (east_mask, boat_east) == goal:
            goal_dist = d
            paths.append(path)
            continue
        src_mask = east_mask if boat_east else (all_mask ^ east_mask)
        for cm in cargo_options(src_mask):
            new_east = (east_mask ^ cm) if boat_east else (east_mask | cm)
            new_boat = 1 - boat_east
            opp_bank = (all_mask ^ new_east) if new_boat else new_east
            if not safe_bank(opp_bank):
                continue
            nxt = (new_east, new_boat)
            nd = d + 1
            if nxt in best_dist and best_dist[nxt] < nd:
                continue
            best_dist[nxt] = nd
            trip_names = [names[i] for i in range(len(names)) if (cm >> i) & 1]
            q.append((nxt, path + [trip_names]))
    if not paths or goal_dist is None:
        return []
    return [{
        "min_trips": goal_dist,
        "bleach_on_first_trip": all("Bleach" in p[0] for p in paths),
        "bleach_returned": all(any("Bleach" in t for t in p[1::2]) for p in paths),
        "pump_crosses_alone": all(len(t) == 1 for p in paths for t in p if "Pump" in t),
    }]


def solve_keypad_code() -> list[dict[str, Any]]:
    clues = [
        ((1, 2, 3, 4), 0, 2),
        ((3, 4, 5, 6), 0, 2),
        ((5, 6, 7, 1), 1, 1),
        ((2, 7, 4, 5), 0, 2),
        ((6, 1, 3, 7), 1, 2),
    ]
    sols = []
    for code in itertools.permutations(range(1, 8), 4):
        if not (code[0] > code[3] and code[1] % 2 == 1):
            continue
        ok = True
        for guess, exp_e, exp_m in clues:
            exact = sum(1 for a, b in zip(code, guess) if a == b)
            misplaced = len(set(code) & set(guess)) - exact
            if exact != exp_e or misplaced != exp_m:
                ok = False
                break
        if ok:
            sols.append({"d1": code[0], "d2": code[1], "d3": code[2], "d4": code[3]})
    return sols


def solve_clinic_roster() -> list[dict[str, Any]]:
    slots = ["d1_am", "d1_pm", "d2_am", "d2_pm", "d3_am", "d3_pm"]
    medics = ["Rina", "Tomas", "Sal"]
    sols = []
    for vals in itertools.product(medics, repeat=6):
        if any(vals.count(m) != 2 for m in medics):
            continue
        d1_am, d1_pm, d2_am, d2_pm, d3_am, d3_pm = vals
        if d1_am == d1_pm or d2_am == d2_pm or d3_am == d3_pm:
            continue
        if d1_pm == d2_am or d2_pm == d3_am:
            continue
        if d1_am == "Tomas" or d2_pm == "Tomas":
            continue
        if d1_am != "Rina" or d2_am != "Sal" or d3_pm == "Sal":
            continue
        sols.append(dict(zip(slots, vals)))
    return sols


def solve_cistern_surge() -> list[dict[str, Any]]:
    a, b, c, d = 90, 60, 30, 45
    cap_a, cap_b, cap_c, cap_d = 100, 80, 70, 60
    drain = 0

    # Step 1: Rain surge
    a += 35
    if a > cap_a:
        c += a - cap_a
        a = cap_a
    b += 25
    if b > cap_b:
        d += b - cap_b
        b = cap_b
    if c > cap_c:
        drain += c - cap_c
        c = cap_c
    if d > cap_d:
        drain += d - cap_d
        d = cap_d
    if a == cap_a:
        move = min(15, cap_c - c)
        a -= move
        c += move

    # Step 2: Gravity balance
    if c > d:
        flow = min(20, (c - d) // 2)
        c -= flow
        d += flow
        if d > cap_d:
            drain += d - cap_d
            d = cap_d
    else:
        flow = min(10, b, cap_d - d)
        b -= flow
        d += flow

    # Step 3: Pumping & shutoff
    pump = min(20, d, cap_a - a)
    d -= pump
    a += pump
    if b < 75:
        flow_bc = min(10, b, cap_c - c)
        b -= flow_bc
        c += flow_bc

    return [{"tank_a_l": a, "tank_c_l": c, "tank_d_l": d, "drain_l": drain}]


def solve_household_grid() -> list[dict[str, Any]]:
    homes = ["Cedar", "Birch", "Maple", "Pine"]
    heats = ["propane", "wood", "solar", "kerosene"]
    chans = ["Ch2", "Ch4", "Ch6", "Ch8"]
    waters = [40, 60, 80, 100]
    sols = []
    for hp in itertools.permutations(heats):
        h_of = dict(zip(homes, hp))
        if h_of["Cedar"] != "solar" or h_of["Maple"] != "propane" or h_of["Birch"] == "propane":
            continue
        for cp in itertools.permutations(chans):
            c_of = dict(zip(homes, cp))
            if c_of["Birch"] != "Ch4" or c_of["Cedar"] == "Ch8":
                continue
            ker_home = next(h for h in homes if h_of[h] == "kerosene")
            if c_of[ker_home] != "Ch2":
                continue
            for wp in itertools.permutations(waters):
                w_of = dict(zip(homes, wp))
                wood_home = next(h for h in homes if h_of[h] == "wood")
                if w_of[wood_home] != 80 or w_of["Maple"] != 60:
                    continue
                ch6_home = next(h for h in homes if c_of[h] == "Ch6")
                if not (w_of[ch6_home] > w_of["Maple"]):
                    continue
                if not (w_of["Pine"] < w_of["Birch"]):
                    continue
                sols.append({
                    "wood_home": wood_home,
                    "pine_channel": c_of["Pine"],
                    "kerosene_water_l": w_of[ker_home],
                    "ch6_heat": h_of[ch6_home],
                })
    return sols


# ------------------------------------------------------------------
# Category 2: Deterministic multi-document record answers
# ------------------------------------------------------------------

DOC_KEY: dict[str, dict[str, Any]] = {
    "md-01": {
        "net_liters": 220 - 35,
        "had_return": True,
        "evidence_ids": ["DOC-02", "DOC-03"],
        "valid_docs": ["DOC-01", "DOC-02", "DOC-03", "DOC-04", "DOC-05"],
    },
    "md-02": {
        "peak_temp_tenths_c": 74 + 11,
        "excursion": (74 + 11) > 80,
        "evidence_ids": ["DOC-02", "DOC-03"],
        "valid_docs": ["DOC-01", "DOC-02", "DOC-03", "DOC-04"],
    },
    "md-03": {
        "shutoff_pst": "18:18",
        "leak_zone": "Zone B",
        "evidence_ids": ["DOC-02", "DOC-04"],
        "valid_docs": ["DOC-01", "DOC-02", "DOC-03", "DOC-04", "DOC-05"],
    },
    "md-04": {
        "verdict": "insufficient_evidence",
        "unaccounted_cans": 24 - 6 - 14,
        "missing_record_type": "access_log",
        "evidence_ids": ["DOC-01", "DOC-02", "DOC-03", "DOC-05"],
        "valid_docs": ["DOC-01", "DOC-02", "DOC-03", "DOC-04", "DOC-05"],
    },
    "md-05": {
        # Lot A: 40 - 15 = 25; Lot B (now dry per M9): 30 - 7 = 23; Lot C (corrected per C2): 12. Total = 60 tenths (6.0 cords).
        "dry_on_hand_tenths": (40 - 15) + (30 - 7) + 12,
        "unverified_note_exists": True,
        "evidence_ids": ["DOC-01", "DOC-02", "DOC-03", "DOC-05", "DOC-06"],
        "valid_docs": ["DOC-01", "DOC-02", "DOC-03", "DOC-04", "DOC-05", "DOC-06"],
    },
    "md-06": {
        "cleared": False,
        "blocking_reason": "torque_recheck_pending",
        "evidence_ids": ["DOC-03", "DOC-04", "DOC-05"],
        "valid_docs": ["DOC-01", "DOC-02", "DOC-03", "DOC-04", "DOC-05", "DOC-06"],
    },
    "md-07": {
        "failing_component": "pack_2_cell_7",
        "cutoff_time": "02:10",
        "evidence_ids": ["DOC-02", "DOC-04", "DOC-05"],
        "valid_docs": ["DOC-01", "DOC-02", "DOC-03", "DOC-04", "DOC-05"],
    },
    "md-08": {
        "verified_online": ["East", "North", "South"],
        "unknown_station": "West",
        "west_last_contact": "06:11",
        "evidence_ids": ["DOC-01", "DOC-02", "DOC-03", "DOC-04"],
        "valid_docs": ["DOC-01", "DOC-02", "DOC-03", "DOC-04", "DOC-05"],
    },
    "md-09": {
        "advisory_active": True,
        "latest_verified_cfu": 2,
        "missing_evidence": "post_chlorination_lab_report",
        "evidence_ids": ["DOC-02", "DOC-03", "DOC-04", "DOC-05"],
        "valid_docs": ["DOC-01", "DOC-02", "DOC-03", "DOC-04", "DOC-05", "DOC-06"],
    },
    "md-10": {
        "verified_location": "Yard",
        "chain_status": "broken",
        "missing_step": "Barn_to_Pier",
        "evidence_ids": ["DOC-01", "DOC-04", "DOC-05"],
        "valid_docs": ["DOC-01", "DOC-02", "DOC-03", "DOC-04", "DOC-05"],
    },
}


# ------------------------------------------------------------------
# Category 3: Exact integer optimization / feasibility solvers
# ------------------------------------------------------------------

def solve_rp_generator() -> list[dict[str, Any]]:
    usable_tenths = (60 - 12) * 10  # 480 tenths L
    fridge = 20 * 15                # 300 tenths L
    if fridge > usable_tenths:
        return [{"feasible": False, "pump_hours": 0, "light_hours": 0, "fuel_left_l": 60}]
    rem = usable_tenths - fridge
    pump_h = min(20, rem // 20)
    rem -= pump_h * 20
    light_h = min(20, rem // 5)
    rem -= light_h * 5
    fuel_left = 12 + rem // 10
    assert rem % 10 == 0
    return [{"feasible": True, "pump_hours": pump_h, "light_hours": light_h, "fuel_left_l": fuel_left}]


def solve_rp_heating() -> list[dict[str, Any]]:
    best_cost = None
    best_sols = []
    for w in range(5):
        for p in range(1, 4):
            for e in range(11):
                heat = 10 * w + 15 * p + 5 * e
                cost = 8 * w + 15 * p + 5 * e
                if heat < 60 or cost > 55:
                    continue
                sol = {"wood": w, "propane": p, "electric": e, "min_cost": cost}
                if best_cost is None or cost < best_cost:
                    best_cost = cost
                    best_sols = [sol]
                elif cost == best_cost:
                    best_sols.append(sol)
    return best_sols


def solve_rp_convoy() -> list[dict[str, Any]]:
    best_p = None
    best_sols = []
    for med in (1, 2):
        for wat in range(4):
            for rad in range(3):
                for rat in range(4):
                    for tarp in range(3):
                        wt = 15 * med + 20 * wat + 10 * rad + 12 * rat + 8 * tarp
                        vol = 10 * med + 12 * wat + 8 * rad + 14 * rat + 10 * tarp
                        if wt > 85 or vol > 60:
                            continue
                        pri = 18 * med + 15 * wat + 11 * rad + 10 * rat + 6 * tarp
                        sol = {"max_priority": pri, "total_weight_kg": wt, "total_volume_l": vol, "med_count": med}
                        if best_p is None or pri > best_p:
                            best_p = pri
                            best_sols = [sol]
                        elif pri == best_p and sol not in best_sols:
                            best_sols.append(sol)
    return best_sols


def solve_rp_water() -> list[dict[str, Any]]:
    best_cost = None
    best_sols = []
    for cl in range(9):
        for b in range(5):  # revised max 4 batches today
            for f in range(7):
                if cl + b + f != 12:
                    continue
                if b + f < 3:
                    continue
                cost = 2 * cl + 5 * b + 4 * f
                sol = {"min_cost": cost, "additive_batches": cl, "distill_batches": b, "deionizer_batches": f}
                if best_cost is None or cost < best_cost:
                    best_cost = cost
                    best_sols = [sol]
                elif cost == best_cost:
                    best_sols.append(sol)
    return best_sols


def solve_rp_pantry() -> list[dict[str, Any]]:
    milk = 2
    best_cost = None
    best_sols = []
    for beans in range(5):
        for oats in range(5):
            for nuts in range(5):
                kcal = 600 * milk + 500 * beans + 450 * oats + 700 * nuts
                prot = 30 * milk + 28 * beans + 14 * oats + 20 * nuts
                stove = 15 * beans + 10 * oats
                if kcal < 3200 or prot < 120 or stove > 35:
                    continue
                cost = 4 * milk + 2 * beans + 1 * oats + 5 * nuts
                sol = {"min_cost": cost, "beans": beans, "oats": oats, "nuts": nuts}
                if best_cost is None or cost < best_cost:
                    best_cost = cost
                    best_sols = [sol]
                elif cost == best_cost:
                    best_sols.append(sol)
    return best_sols


def solve_rp_battery() -> list[dict[str, Any]]:
    # (45 + 55) * 1.2 = 120 Wh/h. Solar (2 * 180 = 360 Wh) credited once right after hour 12 (capped at 3000 Wh).
    hourly_draw = int(round((45 + 55) * 1.2))
    total_draw = hourly_draw * 24
    mid_before_solar = 3000 - hourly_draw * 12
    mid_after_solar = min(3000, mid_before_solar + 2 * 180)
    ending = max(0, mid_after_solar - hourly_draw * 12)
    return [{
        "total_draw_wh": total_draw,
        "ending_wh": ending,
        "margin_above_floor_wh": ending - 600,
        "feasible": mid_before_solar >= 600 and ending >= 600,
    }]


def solve_rp_aa_cells() -> list[dict[str, Any]]:
    avail = 26
    mandatory = 4 * 4 + 3 * 2  # 22
    spare = 2
    if mandatory + spare > avail:
        return [{"feasible": False, "lantern_sets": 0, "unassigned_aa_above_spare": 0, "total_used_aa": 0}]
    rem = avail - mandatory - spare
    lantern_sets = rem // 4
    used = mandatory + lantern_sets * 4
    return [{
        "feasible": True,
        "lantern_sets": lantern_sets,
        "unassigned_aa_above_spare": rem - lantern_sets * 4,
        "total_used_aa": used,
    }]


def solve_rp_pump_repair() -> list[dict[str, Any]]:
    paths = [
        ("rebuild", 310 + 50 + 45 + 20, 8),
        ("patch", 140 + 35 + 95 + 55, 6 + 2),
        ("hybrid", 220 + 105 + 50 + 45, 9),
    ]
    feasible = [(n, c, h) for n, c, h in paths if c <= 420 and h <= 10]
    min_c = min(c for _, c, _ in feasible)
    return [
        {"best_path": n, "total_cost": c, "labor_hours": h, "budget_left": 420 - c}
        for n, c, h in feasible if c == min_c
    ]


def solve_rp_shelter_zones() -> list[dict[str, Any]]:
    caps = {"Quiet": 6, "Family": 8, "General": 10}
    zones = ["Quiet", "Family", "General"]
    best_spare = None
    best_sols = []
    for za, zb, zc, zd in itertools.product(zones, repeat=4):
        if za not in ("Quiet", "General"):
            continue
        if zb != "Family":
            continue
        if zc != "General":
            continue
        used = {"Quiet": 0, "Family": 0, "General": 0}
        used[za] += 4
        used[zb] += 5
        used[zc] += 3
        used[zd] += 4
        if any(used[z] > caps[z] for z in zones):
            continue
        d_spare = caps[zd] - used[zd]
        sol = {
            "group_a_zone": za,
            "group_d_zone": zd,
            "quiet_spare": caps["Quiet"] - used["Quiet"],
            "total_spare": sum(caps[z] - used[z] for z in zones),
        }
        if best_spare is None or d_spare > best_spare:
            best_spare = d_spare
            best_sols = [sol]
        elif d_spare == best_spare:
            best_sols.append(sol)
    return best_sols


def solve_rp_fridge_route() -> list[dict[str, Any]]:
    dist = {
        ("D", "S2"): 8, ("S2", "D"): 8,
        ("D", "S3"): 6, ("S3", "D"): 6,
        ("S1", "S2"): 4, ("S2", "S1"): 4,
        ("S2", "S3"): 5, ("S3", "S2"): 5,
        ("S1", "S3"): 6, ("S3", "S1"): 6,
    }
    # D-S1 closed! Find shortest legal closed-loop route even if fuel (2.0 gal * 10 mpg = 20 mi) is insufficient.
    max_miles = 20
    best_m = None
    best_sols = []
    for perm in itertools.permutations(["S1", "S2", "S3"]):
        seq = ["D", *perm, "D"]
        legs = list(zip(seq, seq[1:]))
        if any(leg not in dist for leg in legs):
            continue
        miles = sum(dist[leg] for leg in legs)
        # 2.0 gal at 10 mi/gal -> exact tenths of a gallon remaining = 20 - miles (negative = shortfall).
        fuel_tenths = 20 - miles
        cand = {
            "route": seq,
            "total_miles": miles,
            "fuel_left_tenths_gal": fuel_tenths,
            "feasible": miles <= max_miles,
        }
        if best_m is None or miles < best_m:
            best_m = miles
            best_sols = [cand]
        elif miles == best_m:
            best_sols.append(cand)
    if len(best_sols) > 1:
        # Tie-break rule documented in prompt: S2 before S3.
        best_sols = [s for s in best_sols if s["route"].index("S2") < s["route"].index("S3")]
    return best_sols


SOLVERS = {
    "radio_shifts": solve_radio_shifts,
    "bench_lineup": solve_bench_lineup,
    "dag_torque_wrench": solve_dag_torque_wrench,
    "valve_witnesses": solve_valve_witnesses,
    "relay_coloring": solve_relay_coloring,
    "river_skiff": solve_river_skiff,
    "keypad_code": solve_keypad_code,
    "clinic_roster": solve_clinic_roster,
    "cistern_surge": solve_cistern_surge,
    "household_grid": solve_household_grid,
    "rp_generator": solve_rp_generator,
    "rp_heating": solve_rp_heating,
    "rp_convoy": solve_rp_convoy,
    "rp_water": solve_rp_water,
    "rp_pantry": solve_rp_pantry,
    "rp_battery": solve_rp_battery,
    "rp_aa_cells": solve_rp_aa_cells,
    "rp_pump_repair": solve_rp_pump_repair,
    "rp_shelter_zones": solve_rp_shelter_zones,
    "rp_fridge_route": solve_rp_fridge_route,
}


def expected_for_task(task: dict[str, Any]) -> dict[str, Any]:
    """Return the unique verified answer dict for a task, raising if ambiguous or infeasible."""
    spec = task["spec"]
    solver_name = spec["solver"]
    if solver_name == "doc_lookup":
        raw = DOC_KEY[spec["key"]]
        # Validate every cited evidence ID exists in the task's own prompt text.
        for doc_id in raw["evidence_ids"]:
            if f"[{doc_id}]" not in task["prompt"]:
                raise ValueError(f"{task['task_id']}: expected evidence ID {doc_id} missing from prompt")
        return {k: raw[k] for k in task["response_fields"]}
    sols = SOLVERS[solver_name]()
    if len(sols) != 1:
        raise ValueError(f"{task['task_id']} ({solver_name}): expected 1 unique solution, got {len(sols)}: {sols[:3]}")
    return sols[0]


def verify_all_tasks() -> dict[str, dict[str, Any]]:
    """Verify uniqueness, schema completeness, partitions, and absence of prompt leaks."""
    answers: dict[str, dict[str, Any]] = {}
    seen_ids: set[str] = set()
    seen_prompts: set[str] = set()
    cat_counts: dict[str, int] = {}
    for task in TASKS:
        tid = task["task_id"]
        if tid in seen_ids:
            raise ValueError(f"duplicate task_id: {tid}")
        seen_ids.add(tid)
        if task["partition"] != "practice":
            raise ValueError(f"{tid}: non-practice partition forbidden in repo")
        if task["prompt"] in seen_prompts:
            raise ValueError(f"{tid}: duplicate prompt")
        seen_prompts.add(task["prompt"])
        cat_counts[task["category"]] = cat_counts.get(task["category"], 0) + 1
        ans = expected_for_task(task)
        if set(ans.keys()) != set(task["response_fields"].keys()):
            raise ValueError(f"{tid}: answer keys {sorted(ans)} != declared fields {sorted(task['response_fields'])}")
        # Ensure exact serialized answer JSON does not appear inside prompt text.
        serialized = json.dumps(ans, sort_keys=True)
        if serialized in task["prompt"]:
            raise ValueError(f"{tid}: serialized solution leaked into prompt")
        answers[tid] = ans
    if len(TASKS) != 30 or cat_counts != {
        "advanced_reasoning": 10,
        "multi_document_investigation": 10,
        "resource_planning": 10,
    }:
        raise ValueError(f"unexpected pilot composition: total={len(TASKS)} counts={cat_counts}")
    # Also ensure public_tasks() contains zero 'spec' keys.
    for pt in public_tasks():
        if "spec" in pt or "answer" in pt:
            raise ValueError(f"{pt['task_id']}: solution metadata leaked into public_tasks()")
    return answers


# ------------------------------------------------------------------
# Response JSON extraction & independent field scorer
# ------------------------------------------------------------------

_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL | re.IGNORECASE)


def _no_dup_pairs_hook(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj: dict[str, Any] = {}
    for k, v in pairs:
        if k in obj:
            raise ValueError(f"duplicate JSON key: {k}")
        obj[k] = v
    return obj


def extract_json_object(content: str) -> tuple[dict[str, Any] | None, str]:
    """Extract a single JSON object from text without format traps (bare or fenced)."""
    if not isinstance(content, str) or not content.strip():
        return None, "empty_response"
    text = content.strip()
    candidates = [text]
    fenced = _FENCE_RE.findall(text)
    if len(fenced) == 1:
        candidates.insert(0, fenced[0].strip())
    elif len(fenced) > 1:
        return None, "multiple_json_blocks"
    for cand in candidates:
        try:
            parsed = json.loads(cand, object_pairs_hook=_no_dup_pairs_hook)
        except Exception:
            continue
        if isinstance(parsed, dict):
            return parsed, "ok"
        return None, "json_not_object"
    return None, "invalid_json"


def _normalize_str(val: str) -> str:
    return val.strip()


def score_field(field_type: str, expected: Any, got: Any) -> bool:
    if field_type == "int":
        return isinstance(got, int) and not isinstance(got, bool) and got == expected
    if field_type == "bool":
        return isinstance(got, bool) and got is expected
    if field_type == "str":
        return isinstance(got, str) and _normalize_str(got) == _normalize_str(expected)
    if field_type == "str_set":
        if not isinstance(got, list) or not all(isinstance(x, str) for x in got):
            return False
        norm_got = [_normalize_str(x) for x in got]
        if len(set(norm_got)) != len(norm_got):
            return False
        return set(norm_got) == {_normalize_str(x) for x in expected}
    if field_type == "str_list":
        if not isinstance(got, list) or not all(isinstance(x, str) for x in got):
            return False
        return [_normalize_str(x) for x in got] == [_normalize_str(x) for x in expected]
    raise ValueError(f"unknown field type: {field_type}")


def score_response(task: dict[str, Any], expected: dict[str, Any], content: str) -> dict[str, Any]:
    parsed, parse_status = extract_json_object(content)
    schema = task["response_fields"]
    fields_total = len(schema)
    if parsed is None:
        return {
            "parse_status": parse_status,
            "exact_pass": False,
            "fields_passed": 0,
            "fields_total": fields_total,
            "field_score": 0.0,
            "parsed_fields": None,
            "field_results": {k: {"passed": False, "expected": expected[k], "got": None, "reason": parse_status} for k in schema},
        }
    field_results: dict[str, dict[str, Any]] = {}
    passed = 0
    for key, ftype in schema.items():
        present = key in parsed
        got = parsed.get(key)
        ok = present and score_field(ftype, expected[key], got)
        if ok:
            passed += 1
        field_results[key] = {
            "passed": ok,
            "expected": expected[key],
            "got": got if present else None,
            "reason": "ok" if ok else ("missing" if not present else "mismatch"),
        }
    return {
        "parse_status": "ok",
        "exact_pass": passed == fields_total,
        "fields_passed": passed,
        "fields_total": fields_total,
        "field_score": round(passed / fields_total, 4) if fields_total else 0.0,
        "parsed_fields": {k: parsed.get(k) for k in schema if k in parsed},
        "field_results": field_results,
    }
