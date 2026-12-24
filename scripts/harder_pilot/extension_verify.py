"""Independent deterministic solvers & record reconcilers for argos-harder-extension/1.0.0."""

from __future__ import annotations

import itertools
import json
from typing import Any

from .extension_tasks import EXTENSION_TASKS, SHARED_MISS_TARGETS, extension_public_tasks


# ------------------------------------------------------------------
# Category 1: advanced_reasoning exhaustive solvers
# ------------------------------------------------------------------

def solve_ex_ar_01(relaxed: bool = False) -> list[dict[str, Any]]:
    names = ["Amber", "Cobalt", "Flint", "Ochre", "Slate"]
    sols = []
    for perm in itertools.permutations(names):
        pos = {n: i + 1 for i, n in enumerate(perm)}
        if pos["Ochre"] != 2:
            continue
        if pos["Amber"] != pos["Flint"] + 1:
            continue
        if not (pos["Slate"] < pos["Cobalt"]):
            continue
        if not relaxed and abs(pos["Slate"] - pos["Amber"]) != 3:
            continue
        sols.append({f"slot_{i + 1}": perm[i] for i in range(5)})
    return sols


def solve_ex_ar_02() -> list[dict[str, Any]]:
    clues = [
        ((1, 2, 3), 1, 1),
        ((2, 4, 5), 1, 1),
        ((3, 5, 1), 1, 1),
        ((5, 2, 4), 0, 2),
    ]
    sols = []
    for c in itertools.permutations(range(1, 6), 3):
        if sum(c) != 10 or not (c[0] < c[2]):
            continue
        if all(
            sum(a == b for a, b in zip(c, g)) == e
            and len(set(c) & set(g)) - sum(a == b for a, b in zip(c, g)) == m
            for g, e, m in clues
        ):
            sols.append({"c1": c[0], "c2": c[1], "c3": c[2]})
    return sols


def solve_ex_ar_03() -> list[dict[str, Any]]:
    jobs = ["Atlas", "Folio", "Ledger", "Zine"]
    sols = []
    for perm in itertools.permutations(jobs):
        pos = {j: i + 1 for i, j in enumerate(perm)}
        if not (pos["Atlas"] < pos["Ledger"]):
            continue
        if pos["Folio"] in (1, 4):
            continue
        if pos["Zine"] + 1 != pos["Folio"]:
            continue
        if pos["Ledger"] == 3 or pos["Zine"] == 1:
            continue
        sols.append({f"pos_{i + 1}": perm[i] for i in range(4)})
    return sols


def solve_ex_ar_04() -> list[dict[str, Any]]:
    crops = ["Beets", "Chard", "Kale", "Leeks", "Peas", "Radish"]
    sols = []
    for perm in itertools.permutations(crops):
        pos = {c: i + 1 for i, c in enumerate(perm)}
        if pos["Peas"] not in (1, 6):
            continue
        if pos["Kale"] + 1 != pos["Chard"]:
            continue
        if pos["Beets"] != 4:
            continue
        if abs(pos["Leeks"] - pos["Peas"]) != 4:
            continue
        if not (pos["Radish"] > pos["Beets"]):
            continue
        if pos["Kale"] == 1:
            continue
        if not (pos["Leeks"] > pos["Chard"]):
            continue
        sols.append({f"frame_{i + 1}": perm[i] for i in range(6)})
    return sols


def solve_ex_ar_05() -> list[dict[str, Any]]:
    letters = ["A", "B", "C", "D", "E", "F", "G"]
    clues = [
        ("ABCD", 0, 1),
        ("CDEF", 1, 1),
        ("EFGA", 1, 2),
        ("BGAE", 1, 2),
        ("FABC", 0, 2),
    ]
    sols = []
    for p in itertools.permutations(letters, 4):
        if not (p[0] < p[3] and p[1] in ("A", "E")):
            continue
        ok = True
        for g, ee, mm in clues:
            exact = sum(1 for a, b in zip(p, g) if a == b)
            mis = len(set(p) & set(g)) - exact
            if exact != ee or mis != mm:
                ok = False
                break
        if ok:
            sols.append({"p1": p[0], "p2": p[1], "p3": p[2], "p4": p[3]})
    return sols


def solve_ex_ar_06() -> list[dict[str, Any]]:
    slots = ["d1_am", "d1_pm", "d2_am", "d2_pm", "d3_am", "d3_pm"]
    vols = ["Nia", "Owen", "Priya"]
    sols = []
    for vals in itertools.product(vols, repeat=6):
        if any(vals.count(v) != 2 for v in vols):
            continue
        d1_am, d1_pm, d2_am, d2_pm, d3_am, d3_pm = vals
        if d1_am == d1_pm or d2_am == d2_pm or d3_am == d3_pm:
            continue
        if d1_pm == d2_am or d2_pm == d3_am:
            continue
        if d1_pm != "Owen" or d3_am != "Priya":
            continue
        if d2_am == "Nia" or d3_pm == "Nia":
            continue
        sols.append(dict(zip(slots, vals)))
    return sols


def solve_ex_ar_07() -> list[dict[str, Any]]:
    obs = ["Hana", "Kofi", "Lina", "Mateo"]
    sols = []
    for perm in itertools.permutations(obs):
        n1, n2, n3, n4 = perm
        pos = {o: i + 1 for i, o in enumerate(perm)}
        if n1 == "Lina" or n2 == "Lina":
            continue
        if pos["Mateo"] != pos["Kofi"] + 1:
            continue
        if n4 == "Hana" or n1 == "Kofi":
            continue
        b2_cands = [o for o in obs if o not in (n1, n2, "Lina")]
        b4 = n1
        if b4 == n4:
            continue
        for b2 in b2_cands:
            sols.append({
                "n1": n1, "n2": n2, "n3": n3, "n4": n4,
                "backup_n2": b2, "backup_n4": b4,
            })
    return sols


def solve_ex_ar_08(relaxed: bool = False) -> list[dict[str, Any]]:
    teams = ["Apex", "Bolt", "Crest", "Drift"]
    sensors = ["lidar", "sonar", "thermal", "vision"]
    masses = [10, 12, 14, 16]
    bays = [1, 2, 3, 4]
    sols = []
    for sp in itertools.permutations(sensors):
        s_of = dict(zip(teams, sp))
        lid_t = next(t for t in teams if s_of[t] == "lidar")
        thm_t = next(t for t in teams if s_of[t] == "thermal")
        snr_t = next(t for t in teams if s_of[t] == "sonar")
        vis_t = next(t for t in teams if s_of[t] == "vision")
        for bp in itertools.permutations(bays):
            b_of = dict(zip(teams, bp))
            if b_of[lid_t] != b_of["Drift"] + 1:
                continue
            if b_of["Bolt"] not in (2, 4):
                continue
            if (s_of["Apex"] == "sonar") == (b_of["Apex"] == 4):
                continue
            for mp in itertools.permutations(masses):
                m_of = dict(zip(teams, mp))
                b1_t = next(t for t in teams if b_of[t] == 1)
                b2_t = next(t for t in teams if b_of[t] == 2)
                b3_t = next(t for t in teams if b_of[t] == 3)
                if m_of[b1_t] + m_of[b2_t] != 22:
                    continue
                if m_of[thm_t] != m_of["Crest"] + 2:
                    continue
                if not (m_of["Bolt"] < m_of[vis_t]):
                    continue
                heavy_t = next(t for t in teams if m_of[t] == 16)
                if abs(b_of[snr_t] - b_of[heavy_t]) != 2:
                    continue
                if not relaxed and not (m_of["Apex"] > m_of["Drift"]):
                    continue
                sols.append({
                    "bay_1_team": b1_t,
                    "bay_3_sensor": s_of[b3_t],
                    "sonar_mass_kg": m_of[snr_t],
                    "vision_bay": b_of[vis_t],
                })
    return sols


def solve_ex_ar_09() -> list[dict[str, Any]]:
    roasters = ["Alder", "Briar", "Cove", "Dune"]
    origins = ["Andes", "Highland", "Island", "Valley"]
    ranks = [1, 2, 3, 4]
    grinds = ["fine", "med", "coarse", "french"]
    sols = []
    for op in itertools.permutations(origins):
        o_of = dict(zip(roasters, op))
        if o_of["Briar"] != "Highland" or o_of["Cove"] == "Andes":
            continue
        val_r = next(r for r in roasters if o_of[r] == "Valley")
        isl_r = next(r for r in roasters if o_of[r] == "Island")
        and_r = next(r for r in roasters if o_of[r] == "Andes")
        for gp in itertools.permutations(grinds):
            g_of = dict(zip(roasters, gp))
            if g_of["Cove"] != "coarse" or g_of["Dune"] != "fine":
                continue
            if g_of["Briar"] == "med":
                continue
            for rp in itertools.permutations(ranks):
                r_of = dict(zip(roasters, rp))
                if r_of["Dune"] != 3 or r_of[val_r] != 4:
                    continue
                if not (r_of[isl_r] > r_of["Alder"]):
                    continue
                if r_of["Alder"] != r_of["Briar"] - 1:
                    continue
                r3_r = next(r for r in roasters if r_of[r] == 3)
                sols.append({
                    "andes_roaster": and_r,
                    "briar_rank": r_of["Briar"],
                    "island_grind": g_of[isl_r],
                    "rank3_origin": o_of[r3_r],
                })
    return sols


def solve_ex_ar_10() -> list[dict[str, Any]]:
    durs = {"B1": 2, "B2": 4, "B3": 2, "B4": 2, "B5": 1}
    best = None
    best_sols: list[dict[str, Any]] = []
    for s1 in (0,):
        e1 = s1 + durs["B1"]
        for s2 in range(e1, 9):
            e2 = s2 + durs["B2"]
            for s3 in range(e1, 9):
                e3 = s3 + durs["B3"]
                for s4 in range(max(e3, e2), 11):
                    e4 = s4 + durs["B4"]
                    s5 = max(e2, e4)
                    e5 = s5 + durs["B5"]
                    if best is not None and e5 > best:
                        continue
                    starts = {"B1": s1, "B2": s2, "B3": s3, "B4": s4, "B5": s5}
                    ok = True
                    for t in range(e5):
                        cap = 1 if t == 4 else 2
                        active = sum(1 for k, st in starts.items() if st <= t < st + durs[k])
                        if active > cap:
                            ok = False
                            break
                    if not ok:
                        continue
                    cand = {"makespan_h": e5, "b2_start_h": s2, "b3_start_h": s3, "b4_start_h": s4}
                    if best is None or e5 < best:
                        best = e5
                        best_sols = [cand]
                    elif cand not in best_sols:
                        best_sols.append(cand)
    return best_sols


# ------------------------------------------------------------------
# Category 2: resource_planning exact integer solvers
# ------------------------------------------------------------------

def solve_ex_rp_01() -> list[dict[str, Any]]:
    usable = 95 - 20
    mand = 3 * 15
    if mand > usable:
        return [{"feasible": False, "herb_cycles": 0, "lawn_cycles": 0, "water_left_l": 95}]
    rem = usable - mand
    herbs = min(3, rem // 8)
    rem -= herbs * 8
    lawn = min(4, rem // 5)
    rem -= lawn * 5
    return [{"feasible": True, "herb_cycles": herbs, "lawn_cycles": lawn, "water_left_l": 20 + rem}]


def solve_ex_rp_02() -> list[dict[str, Any]]:
    # 1440 * 1.25 = 1800 mAh each session.
    s1 = int(round(1440 * 1.25))
    s2 = int(round(1440 * 1.25))
    after_morn = 4000 - s1
    after_solar = min(4000, after_morn + 300)
    ending = max(0, after_solar - s2)
    return [{
        "total_draw_mah": s1 + s2,
        "ending_mah": ending,
        "margin_above_floor_mah": ending - 800,
        "feasible": after_morn >= 800 and ending >= 800,
    }]


def solve_ex_rp_03() -> list[dict[str, Any]]:
    best_c = None
    sols = []
    for talc in range(5):
        for spar in range(4):
            for silica in range(1, 7):
                units = 10 * talc + 15 * spar + 5 * silica
                cost = 6 * talc + 11 * spar + 4 * silica
                if units < 50 or cost > 42:
                    continue
                cand = {"talc": talc, "spar": spar, "silica": silica, "min_cost": cost}
                if best_c is None or cost < best_c:
                    best_c = cost
                    sols = [cand]
                elif cost == best_c:
                    sols.append(cand)
    return sols


def solve_ex_rp_04() -> list[dict[str, Any]]:
    start, reserve = 140, 30
    usable = start - reserve
    mand = 6 * 20
    if mand > usable:
        return [{
            "feasible": False,
            "roll_trays": 0,
            "mandatory_shortfall_tenths": mand - usable,
            "gas_left_if_forced_tenths": max(0, start - mand),
        }]
    rem = usable - mand
    rolls = min(4, rem // 10)
    return [{
        "feasible": True,
        "roll_trays": rolls,
        "mandatory_shortfall_tenths": 0,
        "gas_left_if_forced_tenths": start - mand - rolls * 10,
    }]


def solve_ex_rp_05() -> list[dict[str, Any]]:
    best_c = None
    sols = []
    for sk in range(4):
        for sp in range(3):
            for cp in range(4):
                coax = 10 * sk + 20 * sp
                clips = 3 * sk + 2 * sp + 4 * cp
                cost = 9 * sk + 15 * sp + 5 * cp
                if coax < 40 or clips < 8 or cost > 40:
                    continue
                cand = {"short_kits": sk, "spool_kits": sp, "clip_packs": cp, "min_cost": cost}
                if best_c is None or cost < best_c:
                    best_c = cost
                    sols = [cand]
                elif cost == best_c:
                    sols.append(cand)
    return sols


def solve_ex_rp_06() -> list[dict[str, Any]]:
    best_s = None
    sols = []
    for cp in (1, 2):
        for gl in range(3):
            for lm in range(3):
                for pr in range(4):
                    for fr in range(3):
                        frag = gl + lm
                        wt = 18 * cp + 12 * gl + 8 * lm + 10 * pr + 14 * fr
                        vol = 12 * cp + 10 * gl + 8 * lm + 11 * pr + 14 * fr
                        if frag > 2 or wt > 75 or vol > 55:
                            continue
                        sc = 22 * cp + 16 * gl + 12 * lm + 11 * pr + 13 * fr
                        cand = {"max_score": sc, "total_weight_kg": wt, "total_volume_l": vol, "fragile_used": frag}
                        if best_s is None or sc > best_s:
                            best_s = sc
                            sols = [cand]
                        elif sc == best_s and cand not in sols:
                            sols.append(cand)
    return sols


def solve_ex_rp_07() -> list[dict[str, Any]]:
    st = 2
    best_c = None
    sols = []
    for pr in range(5):
        for cb in range(5):
            for bn in range(5):
                posters = 4 * st + 8 * pr + 5 * cb
                banners = 1 * st + 3 * cb + 4 * bn
                mins = 5 * st + 10 * pr + 12 * cb + 9 * bn
                cost = 4 * st + 6 * pr + 8 * cb + 5 * bn
                if posters < 28 or banners < 10 or mins > 60 or cost > 60:
                    continue
                cand = {"min_cost": cost, "poster_runs": pr, "combo_runs": cb, "banner_runs": bn}
                if best_c is None or cost < best_c:
                    best_c = cost
                    sols = [cand]
                elif cost == best_c:
                    sols.append(cand)
    return sols


def solve_ex_rp_08() -> list[dict[str, Any]]:
    best_v = None
    sols = []
    for br in range(3):
        for fg in range(3):
            for ap in range(4):
                for pr in range(4):
                    cold = br + fg
                    slots = br + fg + 2 * ap + pr
                    wt = 14 * br + 10 * fg + 22 * ap + 16 * pr
                    if cold > 3 or slots > 7 or wt > 90:
                        continue
                    val = 24 * br + 19 * fg + 28 * ap + 20 * pr
                    cand = {"max_value": val, "total_weight_kg": wt, "slots_used": slots, "cold_used": cold}
                    if best_v is None or val > best_v:
                        best_v = val
                        sols = [cand]
                    elif val == best_v and cand not in sols:
                        sols.append(cand)
    return sols


def solve_ex_rp_09() -> list[dict[str, Any]]:
    starter = 1
    best_c = None
    sols = []
    for fo in range(4):
        for cr in range(4):
            for ga in range(4):
                serv = 6 * starter + 8 * fo + 10 * cr + 6 * ga
                sav = 8 * fo + 6 * ga
                mix = 5 * starter + 10 * fo + 12 * cr + 8 * ga
                oven = 10 * starter + 15 * fo + 12 * cr + 14 * ga
                cost = 3 * starter + 7 * fo + 8 * cr + 5 * ga
                if serv < 36 or sav < 14 or mix > 45 or oven > 68:
                    continue
                cand = {"min_cost": cost, "focaccia": fo, "croissant": cr, "galette": ga}
                if best_c is None or cost < best_c:
                    best_c = cost
                    sols = [cand]
                elif cost == best_c:
                    sols.append(cand)
    return sols


def solve_ex_rp_10() -> list[dict[str, Any]]:
    draw_h = int(round(80 * 1.25))  # 100 Wh/h
    b6_pre = 2400 - 6 * draw_h      # 1800
    b6_post = min(2400, b6_pre + 700)  # 2400 (clipped from 2500)
    b14_pre = b6_post - 8 * draw_h  # 1600
    b14_post = min(2400, b14_pre + 600)  # 2200
    b24 = b14_post - 10 * draw_h    # 1200
    min_wh = min(b6_pre, b6_post, b14_pre, b14_post, b24)
    return [{
        "total_draw_wh": draw_h * 24,
        "min_wh_seen": min_wh,
        "ending_wh": b24,
        "feasible": min_wh >= 480,
    }]


# ------------------------------------------------------------------
# Category 3: Deterministic multi-document record reconcilers (8–12 docs)
# ------------------------------------------------------------------

def _reconcile_doc(key: str) -> dict[str, Any]:
    if key == "ex-md-01":
        # 1 pack = 10 packets: Opening(12*10=120) + Restock revised(3*10+2=32) - Checkout(25) + Reversal(25) - Discard(14) = 138
        opening = 12 * 10
        restock_eff = 3 * 10 + 2
        net = opening + restock_eff - 25 + 25 - 14
        return {
            "net_packets": net,
            "has_unsigned_note": True,
            "evidence_ids": ["DOC-01", "DOC-03", "DOC-04", "DOC-05", "DOC-07", "DOC-08"],
        }
    if key == "ex-md-02":
        # 1 bundle = 25 bf. Opening #Y-10 (500) -> #Y-10C (480) -> #Y-10D (460).
        # Sale #C4 (120) -> #C4-C (4*25=100); Return #C4-RET = 25% of 100 = 25.
        # Transfer #T-2 (3*25=75); Partial reversal #T-2R (2*25=50).
        opening = 460
        sale_eff = 4 * 25
        sale_ret = sale_eff // 4
        transfer_out = 3 * 25
        transfer_ret = 2 * 25
        bf = opening - sale_eff + sale_ret - transfer_out + transfer_ret
        return {
            "cedar_bf": bf,
            "shortfall_below_400_bf": max(0, 400 - bf),
            "evidence_ids": ["DOC-01", "DOC-02", "DOC-04", "DOC-05", "DOC-06", "DOC-07", "DOC-08", "DOC-09"],
        }
    if key == "ex-md-03":
        # 1 pallet = 12 bags, 1 box = 4 bags.
        # Opening(5*12=60) - Draw(4*4+2=18) + Restock revised(2*12+4=28) - Return(25% of 28=7) = 63.
        opening = 5 * 12
        draw = 4 * 4 + 2
        restock_eff = 2 * 12 + 4
        restock_ret = restock_eff // 4
        bags = opening - draw + restock_eff - restock_ret
        return {
            "stoneware_bags": bags,
            "reorder_needed_bags": max(0, 75 - bags),
            "evidence_ids": ["DOC-01", "DOC-03", "DOC-06", "DOC-07", "DOC-08"],
        }
    if key == "ex-md-04":
        return {
            "verdict": "insufficient_evidence",
            "deposit_amount_usd": 120,
            "missing_item": "signed_checkin_form",
            "evidence_ids": ["DOC-02", "DOC-04", "DOC-06", "DOC-08", "DOC-09"],
        }
    if key == "ex-md-05":
        return {
            "firmware_version": "v2.4",
            "status": "online",
            "install_date": "2026-12-09",
            "evidence_ids": ["DOC-01", "DOC-03", "DOC-04", "DOC-05", "DOC-07", "DOC-08"],
        }
    if key == "ex-md-06":
        # 1 sack = 15 kg. Opening #IN-1 (300) -> #IN-1C (285) -> #IN-1D (290).
        # Draw #RD-1 (4*15=60) cancelled by #RD-1C (+60). Draw #RD-2 (3*15=45).
        # Transfer #TR-4 (5*15=75); Partial reversal #TR-4R (20% of 75=15). Moisture #ML-1 (-11).
        opening = 290
        rd1 = 4 * 15
        rd2 = 3 * 15
        tr4 = 5 * 15
        tr4_rev = tr4 // 5
        kg = opening - rd1 + rd1 - rd2 - tr4 + tr4_rev - 11
        return {
            "lot_k1_kg": kg,
            "full_12kg_batches": kg // 12,
            "leftover_kg": kg % 12,
            "evidence_ids": ["DOC-01", "DOC-03", "DOC-04", "DOC-05", "DOC-06", "DOC-07", "DOC-09", "DOC-10", "DOC-11"],
        }
    if key == "ex-md-07":
        # Cap #GA-1 (650) -> #GA-2 (680).
        # #IV-101 revised to 460 by #IV-101C; #CM-11 = -10% of 460 = -46.
        # #IV-103 = 210; #SC-4 = +40; #SC-4R = -40; #IV-104 = 130.
        iv101_eff = 460
        cm11 = iv101_eff // 10
        net = (iv101_eff - cm11) + 210 + 40 - 40 + 130
        cap = 680
        return {
            "net_eligible_usd": net,
            "reimbursable_usd": min(net, cap),
            "over_cap_usd": max(0, net - cap),
            "evidence_ids": ["DOC-03", "DOC-04", "DOC-06", "DOC-07", "DOC-08", "DOC-09", "DOC-10", "DOC-11", "DOC-12"],
        }
    if key == "ex-md-08":
        # 1 carton = 10 tubes.
        # Opening(9*10=90) + Donation revised(3*10=30) - Return(1/5 of 30=6) - Swap(4*10=40) + PartialRev(14) - WriteOff revised(9) = 79.
        opening = 9 * 10
        don_eff = 3 * 10
        don_ret = don_eff // 5
        swap = 4 * 10
        tubes = opening + don_eff - don_ret - swap + 14 - 9
        return {
            "tubes_26in": tubes,
            "full_bins_of_12": tubes // 12,
            "loose_tubes": tubes % 12,
            "evidence_ids": ["DOC-01", "DOC-03", "DOC-04", "DOC-05", "DOC-06", "DOC-08", "DOC-10", "DOC-11"],
        }
    if key == "ex-md-09":
        return {
            "cleared": False,
            "missing_proof": "manual_lock_check",
            "last_verified_pst": "15:15",
            "evidence_ids": ["DOC-01", "DOC-04", "DOC-05", "DOC-06", "DOC-07", "DOC-09"],
        }
    if key == "ex-md-10":
        # 1 skid = 40 reams, 1 case = 5 reams.
        # Opening(5*40=200) + PO revised by #PO-11D (20*5=100) - Return(15% of 100=15) - TR7(10*5=50) + TR7R(50) - SP3(18) = 267.
        opening = 5 * 40
        po_eff = 20 * 5
        po_ret = (po_eff * 15) // 100
        tr7 = 10 * 5
        reams = opening + po_eff - po_ret - tr7 + tr7 - 18
        return {
            "verified_reams_80g": reams,
            "unverified_disposal_pending": True,
            "overflow_reams_above_250": max(0, reams - 250),
            "evidence_ids": ["DOC-01", "DOC-03", "DOC-05", "DOC-06", "DOC-07", "DOC-08", "DOC-09", "DOC-10", "DOC-11"],
        }
    raise ValueError(f"unknown doc key: {key}")


EXTENSION_SOLVERS = {
    "ex_ar_01": solve_ex_ar_01,
    "ex_ar_02": solve_ex_ar_02,
    "ex_ar_03": solve_ex_ar_03,
    "ex_ar_04": solve_ex_ar_04,
    "ex_ar_05": solve_ex_ar_05,
    "ex_ar_06": solve_ex_ar_06,
    "ex_ar_07": solve_ex_ar_07,
    "ex_ar_08": solve_ex_ar_08,
    "ex_ar_09": solve_ex_ar_09,
    "ex_ar_10": solve_ex_ar_10,
    "ex_rp_01": solve_ex_rp_01,
    "ex_rp_02": solve_ex_rp_02,
    "ex_rp_03": solve_ex_rp_03,
    "ex_rp_04": solve_ex_rp_04,
    "ex_rp_05": solve_ex_rp_05,
    "ex_rp_06": solve_ex_rp_06,
    "ex_rp_07": solve_ex_rp_07,
    "ex_rp_08": solve_ex_rp_08,
    "ex_rp_09": solve_ex_rp_09,
    "ex_rp_10": solve_ex_rp_10,
}


def expected_for_extension_task(task: dict[str, Any]) -> dict[str, Any]:
    spec = task["spec"]
    sname = spec["solver"]
    if sname == "ex_doc":
        ans = _reconcile_doc(spec["key"])
        for doc_id in ans["evidence_ids"]:
            if f"[{doc_id}]" not in task["prompt"]:
                raise ValueError(f"{task['task_id']}: evidence ID {doc_id} missing from prompt")
        return {k: ans[k] for k in task["response_fields"]}
    sols = EXTENSION_SOLVERS[sname]()
    if len(sols) != 1:
        raise ValueError(f"{task['task_id']} ({sname}): expected 1 unique solution, got {len(sols)}: {sols[:3]}")
    return sols[0]


def verify_all_extension_tasks() -> dict[str, dict[str, Any]]:
    answers: dict[str, dict[str, Any]] = {}
    seen_ids: set[str] = set()
    seen_prompts: set[str] = set()
    cat_counts: dict[str, int] = {}
    for task in EXTENSION_TASKS:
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
        ans = expected_for_extension_task(task)
        if set(ans.keys()) != set(task["response_fields"].keys()):
            raise ValueError(f"{tid}: answer keys {sorted(ans)} != declared fields {sorted(task['response_fields'])}")
        if json.dumps(ans, sort_keys=True) in task["prompt"]:
            raise ValueError(f"{tid}: serialized answer leaked into prompt")
        answers[tid] = ans
    if len(EXTENSION_TASKS) != 30 or cat_counts != {
        "advanced_reasoning": 10,
        "multi_document_investigation": 10,
        "resource_planning": 10,
    }:
        raise ValueError(f"unexpected extension composition: total={len(EXTENSION_TASKS)} counts={cat_counts}")
    for pt in extension_public_tasks():
        if "spec" in pt or "answer" in pt or "maps_from" in pt:
            raise ValueError(f"{pt['task_id']}: internal metadata leaked into public tasks")
    # Ensure all 10 target shared misses from pilot 1.0.1 are mapped to real extension IDs.
    for pilot_id, ext_ids in SHARED_MISS_TARGETS.items():
        if not ext_ids:
            raise ValueError(f"pilot target {pilot_id} has no mapped extension tasks")
        for eid in ext_ids:
            if eid not in seen_ids:
                raise ValueError(f"pilot target {pilot_id} maps to unknown task {eid}")
    return answers
