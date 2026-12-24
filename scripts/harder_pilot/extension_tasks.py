"""Versioned 30-task extension benchmark (practice-only, fictional non-safety).

Targets all ten shared 2048 misses from argos-harder-pilot/1.0.1:
  ar-02 (lineup), ar-07 (feedback deduction), ar-08 (constrained roster),
  ar-10 (multivariate matching), rp-01 (prioritized reserve),
  rp-02 (least-cost mix), rp-03 (multi-limit cargo), rp-05 (limited-time menu),
  rp-07 (battery accounting), md-05 (corrected inventory).

Kept strictly separate from pilot 1.0.1 (distinct IDs, version, and hash).
No unseen transfer / heldout items exist in this repository.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

EXTENSION_VERSION = "argos-harder-extension/1.0.0"

# Explicit mapping required from all 10 shared 2048 misses in pilot 1.0.1.
SHARED_MISS_TARGETS: dict[str, list[str]] = {
    "ar-02": ["ex-ar-01", "ex-ar-04"],
    "ar-07": ["ex-ar-02", "ex-ar-05"],
    "ar-08": ["ex-ar-06", "ex-ar-07", "ex-ar-10"],
    "ar-10": ["ex-ar-08", "ex-ar-09"],
    "rp-01": ["ex-rp-01", "ex-rp-04"],
    "rp-02": ["ex-rp-03", "ex-rp-05"],
    "rp-03": ["ex-rp-06", "ex-rp-08"],
    "rp-05": ["ex-rp-07", "ex-rp-09"],
    "rp-07": ["ex-rp-02", "ex-rp-10"],
    "md-05": ["ex-md-01", "ex-md-02", "ex-md-03", "ex-md-06"],
}

EXTENSION_TASKS: list[dict[str, Any]] = [
    # ------------------------------------------------------------------
    # Category 1: advanced_reasoning (10 tasks: 3 tier-1, 4 tier-2, 3 tier-3)
    # ------------------------------------------------------------------
    {
        "task_id": "ex-ar-01",
        "category": "advanced_reasoning",
        "tier": 1,
        "partition": "practice",
        "maps_from": "ar-02",
        "title": "Print shop drying-rack lineup",
        "prompt": (
            "Five print trays (Amber, Cobalt, Flint, Ochre, Slate) occupy distinct rack slots numbered 1 to 5 in a row.\n"
            "Constraints:\n"
            "1. Ochre sits in slot 2.\n"
            "2. Amber sits immediately to the right of Flint (slot[Amber] = slot[Flint] + 1).\n"
            "3. Slate sits strictly to the left of Cobalt.\n"
            "4. Exactly 2 slots sit between Slate and Amber (|slot[Slate] - slot[Amber]| = 3).\n\n"
            "Return ONLY a JSON object with these keys and types (values are tray names):\n"
            "- \"slot_1\": string\n"
            "- \"slot_2\": string\n"
            "- \"slot_3\": string\n"
            "- \"slot_4\": string\n"
            "- \"slot_5\": string"
        ),
        "response_fields": {"slot_1": "str", "slot_2": "str", "slot_3": "str", "slot_4": "str", "slot_5": "str"},
        "spec": {"solver": "ex_ar_01"},
    },
    {
        "task_id": "ex-ar-02",
        "category": "advanced_reasoning",
        "tier": 1,
        "partition": "practice",
        "maps_from": "ar-07",
        "title": "Pottery kiln 3-digit dial deduction",
        "prompt": (
            "A pottery kiln lock uses 3 DISTINCT integer digits from {1, 2, 3, 4, 5} in positions c1, c2, c3.\n"
            "exact = right digit in right slot; misplaced = right digit in wrong slot:\n"
            "- Guess 123: exact 1, misplaced 1\n"
            "- Guess 245: exact 1, misplaced 1\n"
            "- Guess 351: exact 1, misplaced 1\n"
            "- Guess 524: exact 0, misplaced 2\n"
            "Extra constraint: c1 + c2 + c3 = 10 and c1 < c3.\n\n"
            "Return ONLY a JSON object with these keys and types (each value is an integer 1..5):\n"
            "- \"c1\": integer\n"
            "- \"c2\": integer\n"
            "- \"c3\": integer"
        ),
        "response_fields": {"c1": "int", "c2": "int", "c3": "int"},
        "spec": {"solver": "ex_ar_02"},
    },
    {
        "task_id": "ex-ar-03",
        "category": "advanced_reasoning",
        "tier": 1,
        "partition": "practice",
        "maps_from": "new_foundational",
        "title": "Bookbinding press turn order",
        "prompt": (
            "Four binding jobs (Atlas, Folio, Ledger, Zine) run sequentially in positions 1, 2, 3, and 4.\n"
            "Constraints:\n"
            "1. Atlas runs before Ledger.\n"
            "2. Folio is NOT in position 1 and NOT in position 4.\n"
            "3. Zine runs immediately before Folio (pos[Zine] + 1 = pos[Folio]).\n"
            "4. Ledger does NOT run in position 3.\n"
            "5. Zine does NOT run in position 1.\n\n"
            "Return ONLY a JSON object with these keys and types (values are job names):\n"
            "- \"pos_1\": string\n"
            "- \"pos_2\": string\n"
            "- \"pos_3\": string\n"
            "- \"pos_4\": string"
        ),
        "response_fields": {"pos_1": "str", "pos_2": "str", "pos_3": "str", "pos_4": "str"},
        "spec": {"solver": "ex_ar_03"},
    },
    {
        "task_id": "ex-ar-04",
        "category": "advanced_reasoning",
        "tier": 2,
        "partition": "practice",
        "maps_from": "ar-02",
        "title": "Community garden cold-frame row",
        "prompt": (
            "Six crops (Beets, Chard, Kale, Leeks, Peas, Radish) occupy distinct frames numbered 1 to 6 left-to-right.\n"
            "Constraints:\n"
            "1. Peas is at one end (frame 1 or frame 6).\n"
            "2. Kale is immediately to the left of Chard (frame[Kale] + 1 = frame[Chard]).\n"
            "3. Beets sits in frame 4.\n"
            "4. Exactly 3 frames sit between Leeks and Peas (|frame[Leeks] - frame[Peas]| = 4).\n"
            "5. Radish sits strictly to the right of Beets.\n"
            "6. Kale is NOT in frame 1.\n"
            "7. Leeks sits strictly to the right of Chard.\n\n"
            "Return ONLY a JSON object with these keys and types (values are crop names):\n"
            "- \"frame_1\": string\n"
            "- \"frame_2\": string\n"
            "- \"frame_3\": string\n"
            "- \"frame_4\": string\n"
            "- \"frame_5\": string\n"
            "- \"frame_6\": string"
        ),
        "response_fields": {
            "frame_1": "str", "frame_2": "str", "frame_3": "str",
            "frame_4": "str", "frame_5": "str", "frame_6": "str",
        },
        "spec": {"solver": "ex_ar_04"},
    },
    {
        "task_id": "ex-ar-05",
        "category": "advanced_reasoning",
        "tier": 2,
        "partition": "practice",
        "maps_from": "ar-07",
        "title": "Archive shelf 4-letter tag deduction",
        "prompt": (
            "A 4-letter shelf tag uses 4 DISTINCT letters from {A, B, C, D, E, F, G} in positions p1, p2, p3, p4.\n"
            "exact = right letter in right position; misplaced = right letter in wrong position:\n"
            "- Guess ABCD: exact 0, misplaced 1\n"
            "- Guess CDEF: exact 1, misplaced 1\n"
            "- Guess EFGA: exact 1, misplaced 2\n"
            "- Guess BGAE: exact 1, misplaced 2\n"
            "- Guess FABC: exact 0, misplaced 2\n"
            "Extra constraint: p1 comes earlier alphabetically than p4, and p2 is a vowel (A or E).\n\n"
            "Return ONLY a JSON object with these keys and types (single uppercase letters A..G):\n"
            "- \"p1\": string\n"
            "- \"p2\": string\n"
            "- \"p3\": string\n"
            "- \"p4\": string"
        ),
        "response_fields": {"p1": "str", "p2": "str", "p3": "str", "p4": "str"},
        "spec": {"solver": "ex_ar_05"},
    },
    {
        "task_id": "ex-ar-06",
        "category": "advanced_reasoning",
        "tier": 2,
        "partition": "practice",
        "maps_from": "ar-08",
        "title": "Three-day boathouse dock roster",
        "prompt": (
            "Three volunteers (Nia, Owen, Priya) cover 6 dock shifts across 3 days: "
            "d1_am, d1_pm, d2_am, d2_pm, d3_am, d3_pm.\n"
            "Constraints:\n"
            "1. Each volunteer works EXACTLY 2 shifts total and never both shifts on the same day.\n"
            "2. Cooldown: whoever works d1_pm cannot work d2_am; whoever works d2_pm cannot work d3_am.\n"
            "3. Owen works d1_pm.\n"
            "4. Nia is unavailable on d2_am and d3_pm.\n"
            "5. Priya works d3_am.\n\n"
            "Return ONLY a JSON object with these keys and types (values are volunteer names):\n"
            "- \"d1_am\": string\n"
            "- \"d1_pm\": string\n"
            "- \"d2_am\": string\n"
            "- \"d2_pm\": string\n"
            "- \"d3_am\": string\n"
            "- \"d3_pm\": string"
        ),
        "response_fields": {
            "d1_am": "str", "d1_pm": "str", "d2_am": "str",
            "d2_pm": "str", "d3_am": "str", "d3_pm": "str",
        },
        "spec": {"solver": "ex_ar_06"},
    },
    {
        "task_id": "ex-ar-07",
        "category": "advanced_reasoning",
        "tier": 2,
        "partition": "practice",
        "maps_from": "ar-08",
        "title": "Four-night observatory lead schedule",
        "prompt": (
            "Four club observers (Hana, Kofi, Lina, Mateo) fill 4 consecutive lead slots (n1, n2, n3, n4) — one each — "
            "plus backup observers on n2 and n4 (a night's backup must differ from that night's lead).\n"
            "Constraints:\n"
            "1. Each observer leads exactly 1 night.\n"
            "2. Lina cannot lead n1 or n2.\n"
            "3. Mateo leads immediately after Kofi (night[Mateo] = night[Kofi] + 1).\n"
            "4. Hana is NOT on n4.\n"
            "5. Kofi cannot lead n1.\n"
            "6. Backup on n2 must be someone who did NOT lead n1 or n2 and is NOT Lina.\n"
            "7. Backup on n4 must be the observer who led n1.\n\n"
            "Return ONLY a JSON object with these keys and types (values are observer names):\n"
            "- \"n1\": string\n"
            "- \"n2\": string\n"
            "- \"n3\": string\n"
            "- \"n4\": string\n"
            "- \"backup_n2\": string\n"
            "- \"backup_n4\": string"
        ),
        "response_fields": {
            "n1": "str", "n2": "str", "n3": "str",
            "n4": "str", "backup_n2": "str", "backup_n4": "str",
        },
        "spec": {"solver": "ex_ar_07"},
    },
    {
        "task_id": "ex-ar-08",
        "category": "advanced_reasoning",
        "tier": 3,
        "partition": "practice",
        "maps_from": "ar-10",
        "title": "Four-team robotics fair grid",
        "prompt": (
            "Four club teams (Apex, Bolt, Crest, Drift) each have a UNIQUE sensor {lidar, sonar, thermal, vision}, "
            "UNIQUE frame {alloy, carbon, plywood, steel}, and UNIQUE battery voltage {24, 36, 48, 60} V.\n"
            "Clues:\n"
            "1. The lidar team runs a 48 V battery.\n"
            "2. Bolt uses a carbon frame and does NOT use sonar.\n"
            "3. The plywood team runs a strictly higher voltage than Crest.\n"
            "4. Apex uses the thermal sensor.\n"
            "5. Crest uses sonar and a 36 V battery.\n"
            "6. Drift runs a strictly lower voltage than Bolt.\n"
            "7. The vision team uses an alloy frame.\n"
            "8. Apex does NOT use a steel frame.\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"lidar_team\": string (team name)\n"
            "- \"drift_frame\": string (one of alloy, carbon, plywood, steel)\n"
            "- \"vision_voltage_v\": integer (one of 24, 36, 48, 60)\n"
            "- \"plywood_sensor\": string (one of lidar, sonar, thermal, vision)"
        ),
        "response_fields": {
            "lidar_team": "str", "drift_frame": "str",
            "vision_voltage_v": "int", "plywood_sensor": "str",
        },
        "spec": {"solver": "ex_ar_08"},
    },
    {
        "task_id": "ex-ar-09",
        "category": "advanced_reasoning",
        "tier": 3,
        "partition": "practice",
        "maps_from": "ar-10",
        "title": "Four-roaster coffee tasting matrix",
        "prompt": (
            "Four fictional roasters (Alder, Briar, Cove, Dune) each enter a UNIQUE bean origin {Andes, Highland, Island, Valley}, "
            "UNIQUE roast level rank {1=light, 2=medium, 3=dark, 4=espresso}, and UNIQUE grind coarseness {fine, med, coarse, french}.\n"
            "Clues:\n"
            "1. Briar uses Highland beans.\n"
            "2. Cove uses coarse grind.\n"
            "3. The Island roaster has roast rank strictly higher than Alder.\n"
            "4. Dune has roast rank 3 (dark) and uses fine grind.\n"
            "5. The Valley roaster has roast rank 4 (espresso).\n"
            "6. Alder's roast rank is exactly 1 lower than Briar's roast rank.\n"
            "7. Cove does NOT use Andes beans.\n"
            "8. Highland is NOT paired with med grind.\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"andes_roaster\": string (roaster name)\n"
            "- \"briar_rank\": integer (one of 1, 2, 3, 4)\n"
            "- \"island_grind\": string (one of fine, med, coarse, french)\n"
            "- \"rank3_origin\": string (one of Andes, Highland, Island, Valley)"
        ),
        "response_fields": {
            "andes_roaster": "str", "briar_rank": "int",
            "island_grind": "str", "rank3_origin": "str",
        },
        "spec": {"solver": "ex_ar_09"},
    },
    {
        "task_id": "ex-ar-10",
        "category": "advanced_reasoning",
        "tier": 3,
        "partition": "practice",
        "maps_from": "ar-08",
        "title": "Bicycle co-op schedule with truing stand",
        "prompt": (
            "Five integer-hour bike build tasks (B1..B5) run on two identical mechanic bays starting at hour 0 (non-preemptive).\n"
            "Durations and prerequisites:\n"
            "- B1 (strip frame): 2 h, no prereq\n"
            "- B2 (front wheel & hub rebuild): 4 h, prereq B1\n"
            "- B3 (mount drivetrain): 2 h, prereq B1\n"
            "- B4 (true rear wheel): 2 h, prereq B3\n"
            "- B5 (final brake check): 1 h, prereqs B2 and B4\n"
            "Extra constraints:\n"
            "- B2 and B4 share the single truing stand, so they cannot overlap.\n"
            "- During hour [4, 5) ONLY 1 mechanic bay is open (the other mechanic takes a mandatory break).\n"
            "Among all minimum-makespan feasible schedules where B2 runs before B4, report the unique minimum makespan "
            "and start hours of B2, B3, and B4.\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"makespan_h\": integer (hours)\n"
            "- \"b2_start_h\": integer (hour)\n"
            "- \"b3_start_h\": integer (hour)\n"
            "- \"b4_start_h\": integer (hour)"
        ),
        "response_fields": {"makespan_h": "int", "b2_start_h": "int", "b3_start_h": "int", "b4_start_h": "int"},
        "spec": {"solver": "ex_ar_10"},
    },
    # ------------------------------------------------------------------
    # Category 2: resource_planning (10 tasks: 3 tier-1, 4 tier-2, 3 tier-3)
    # ------------------------------------------------------------------
    {
        "task_id": "ex-rp-01",
        "category": "resource_planning",
        "tier": 1,
        "partition": "practice",
        "maps_from": "rp-01",
        "title": "Greenhouse rainwater prioritized irrigation",
        "prompt": (
            "A greenhouse cistern starts with 95 L of rainwater. Hard rule: keep AT LEAST 20 L reserve at all times.\n"
            "Original plan needed 2 orchid cycles; REVISED hot spell requires 3 orchid cycles.\n"
            "Loads (strict priority order, integer cycles only):\n"
            "- Orchid misting (mandatory, 3 cycles): 15 L/cycle\n"
            "- Herb beds (second priority, max 3 cycles): 8 L/cycle\n"
            "- Lawn patch (lowest priority, max 4 cycles): 5 L/cycle\n"
            "First run all 3 orchid cycles, then run as many full herb cycles as usable water permits, then as many full lawn cycles as remain.\n"
            "Report feasible (can all 3 mandatory orchid cycles run without dropping below 20 L?), herb_cycles, lawn_cycles, and water_left_l.\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"feasible\": boolean\n"
            "- \"herb_cycles\": integer (cycles)\n"
            "- \"lawn_cycles\": integer (cycles)\n"
            "- \"water_left_l\": integer (liters)"
        ),
        "response_fields": {"feasible": "bool", "herb_cycles": "int", "lawn_cycles": "int", "water_left_l": "int"},
        "spec": {"solver": "ex_rp_01"},
    },
    {
        "task_id": "ex-rp-02",
        "category": "resource_planning",
        "tier": 1,
        "partition": "practice",
        "maps_from": "rp-07",
        "title": "Model club LiPo field pack rotation",
        "prompt": (
            "A model-glider club starts with a 4000 mAh field charging bank. Keep AT LEAST 800 mAh (20%) reserve floor.\n"
            "Original flying plan drew 1440 mAh in the morning and 1440 mAh in the afternoon.\n"
            "REVISED headwind adds +25% draw to BOTH sessions (multiply each by 1.25; exact integer mAh).\n"
            "A folding solar panel adds 300 mAh once at midday (bank capped at 4000 mAh).\n"
            "Order of events: morning draw runs first, then solar is credited (capped at 4000 mAh), then afternoon draw runs.\n"
            "Even if infeasible, still compute full total_draw_mah, ending_mah (clamped at 0 only if negative), and "
            "margin_above_floor_mah = ending_mah - 800 (negative means shortfall below the 800 mAh floor).\n"
            "feasible is true only if bank stays >= 800 mAh after morning draw AND at end of day.\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"total_draw_mah\": integer (mAh)\n"
            "- \"ending_mah\": integer (mAh)\n"
            "- \"margin_above_floor_mah\": integer (signed mAh, negative if shortfall)\n"
            "- \"feasible\": boolean"
        ),
        "response_fields": {
            "total_draw_mah": "int", "ending_mah": "int",
            "margin_above_floor_mah": "int", "feasible": "bool",
        },
        "spec": {"solver": "ex_rp_02"},
    },
    {
        "task_id": "ex-rp-03",
        "category": "resource_planning",
        "tier": 1,
        "partition": "practice",
        "maps_from": "rp-02",
        "title": "Pottery studio glaze raw-material mix",
        "prompt": (
            "A pottery studio needs AT LEAST 50 binder units for a kiln firing. Integer bags only:\n"
            "- Talc: 10 binder units, $6/bag (max stock 4 bags)\n"
            "- Spar: 15 binder units, originally $10/bag — REVISED supplier price: $11/bag (max stock 3 bags)\n"
            "- Silica: 5 binder units, $4/bag (max stock 6 bags)\n"
            "Hard rules: total budget <= $42, and you MUST purchase AT LEAST 1 Silica bag and count its 5 binder units "
            "toward the >= 50 binder requirement and $42 budget.\n"
            "Find the unique combination meeting >= 50 binder units at MINIMUM total cost.\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"talc\": integer (bags)\n"
            "- \"spar\": integer (bags)\n"
            "- \"silica\": integer (bags)\n"
            "- \"min_cost\": integer (dollars)"
        ),
        "response_fields": {"talc": "int", "spar": "int", "silica": "int", "min_cost": "int"},
        "spec": {"solver": "ex_rp_03"},
    },
    {
        "task_id": "ex-rp-04",
        "category": "resource_planning",
        "tier": 2,
        "partition": "practice",
        "maps_from": "rp-01",
        "title": "Bakery oven gas tank revised catering order",
        "prompt": (
            "A bakery starts with 140 tenths-of-a-kg (14.0 kg) of oven gas and must keep AT LEAST 30 tenths (3.0 kg) reserve.\n"
            "Original morning bake needed 4 sourdough batches; REVISED catering order requires 6 sourdough batches (mandatory).\n"
            "Gas use per integer batch:\n"
            "- Sourdough batch (mandatory, 6 batches): 20 tenths (2.0 kg)/batch\n"
            "- Roll tray (optional, max 4): 10 tenths (1.0 kg)/tray\n"
            "Check whether usable gas (140 - 30 = 110 tenths) can cover the mandatory 6 sourdough batches.\n"
            "If infeasible, report feasible: false, roll_trays: 0, mandatory_shortfall_tenths = (mandatory_needed - usable_gas), and gas_left_if_forced_tenths = max(0, 140 - mandatory_needed).\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"feasible\": boolean\n"
            "- \"roll_trays\": integer (trays)\n"
            "- \"mandatory_shortfall_tenths\": integer (tenths of kg, 0 if feasible)\n"
            "- \"gas_left_if_forced_tenths\": integer (tenths of kg)"
        ),
        "response_fields": {
            "feasible": "bool", "roll_trays": "int",
            "mandatory_shortfall_tenths": "int", "gas_left_if_forced_tenths": "int",
        },
        "spec": {"solver": "ex_rp_04"},
    },
    {
        "task_id": "ex-rp-05",
        "category": "resource_planning",
        "tier": 2,
        "partition": "practice",
        "maps_from": "rp-02",
        "title": "Radio club mast cable and clip order",
        "prompt": (
            "A radio club needs AT LEAST 40 meters of outdoor coax AND AT LEAST 8 grounding clips. Integer packs only:\n"
            "- Short kit (10 m coax + 3 clips): $9/kit (max 3 kits)\n"
            "- Spool kit (20 m coax + 2 clips): $15/kit (max 2 kits)\n"
            "- Clip pack (0 m coax + 4 clips): originally $4/pack — REVISED price: $5/pack (max 3 packs)\n"
            "Total budget cap is $40. Find the unique combination meeting BOTH >= 40 m coax AND >= 8 clips at MINIMUM total cost.\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"short_kits\": integer (kits)\n"
            "- \"spool_kits\": integer (kits)\n"
            "- \"clip_packs\": integer (packs)\n"
            "- \"min_cost\": integer (dollars)"
        ),
        "response_fields": {"short_kits": "int", "spool_kits": "int", "clip_packs": "int", "min_cost": "int"},
        "spec": {"solver": "ex_rp_05"},
    },
    {
        "task_id": "ex-rp-06",
        "category": "resource_planning",
        "tier": 2,
        "partition": "practice",
        "maps_from": "rp-03",
        "title": "Museum artifact crate van load",
        "prompt": (
            "Pack a museum transfer van. Limits after REVISED axle check: weight <= 75 kg, volume <= 55 L, "
            "AND at most 2 fragile-slot crates total (only Glass and Lamp count as fragile!).\n"
            "Integer crate counts:\n"
            "- Centerpiece (mandatory: >= 1, max 2, non-fragile): 18 kg, 12 L, display score 22\n"
            "- Glass (0..2, FRAGILE): 12 kg, 10 L, display score 16\n"
            "- Lamp (0..2, FRAGILE): 8 kg, 8 L, display score 12\n"
            "- Print (0..3, non-fragile): 10 kg, 11 L, display score 11\n"
            "- Frame (0..2, non-fragile): 14 kg, 14 L, display score 13\n"
            "Maximize total display score within weight, volume, fragile-slot, and Centerpiece >= 1 limits.\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"max_score\": integer\n"
            "- \"total_weight_kg\": integer (kg)\n"
            "- \"total_volume_l\": integer (liters)\n"
            "- \"fragile_used\": integer (crates)"
        ),
        "response_fields": {"max_score": "int", "total_weight_kg": "int", "total_volume_l": "int", "fragile_used": "int"},
        "spec": {"solver": "ex_rp_06"},
    },
    {
        "task_id": "ex-rp-07",
        "category": "resource_planning",
        "tier": 2,
        "partition": "practice",
        "maps_from": "rp-05",
        "title": "Print-shop afternoon press and ink run",
        "prompt": (
            "Complete an afternoon print-shop run within <= 60 press minutes and <= $60 ink budget.\n"
            "MUST include ALL 2 expiring pre-inked stencil jobs today (fixed requirement).\n"
            "Targets: >= 28 posters AND >= 10 banners.\n"
            "Integer batches:\n"
            "- Stencil (MUST take ALL 2): 4 posters, 1 banner, 5 min, $4/batch\n"
            "- Poster run (0..4): 8 posters, 0 banners, 10 min, $6/batch\n"
            "- Combo run (0..4): 5 posters, 3 banners, 12 min, $8/batch\n"
            "- Banner run (0..4): 0 posters, 4 banners, 9 min, $5/batch\n"
            "Find the MINIMUM total cost (including the 2 required stencil batches) meeting posters, banners, and press-time limits.\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"min_cost\": integer (dollars)\n"
            "- \"poster_runs\": integer (batches)\n"
            "- \"combo_runs\": integer (batches)\n"
            "- \"banner_runs\": integer (batches)"
        ),
        "response_fields": {"min_cost": "int", "poster_runs": "int", "combo_runs": "int", "banner_runs": "int"},
        "spec": {"solver": "ex_rp_07"},
    },
    {
        "task_id": "ex-rp-08",
        "category": "resource_planning",
        "tier": 3,
        "partition": "practice",
        "maps_from": "rp-03",
        "title": "Orchard harvest cart multi-limit load",
        "prompt": (
            "Load an orchard cart to the farmers market. REVISED damaged wheel lowers weight cap from 110 kg to 90 kg.\n"
            "Other limits: total crate slots <= 7, AND cold-bin slots <= 3 (only Berry and Fig require cold bins!).\n"
            "Integer bin counts:\n"
            "- Berry (0..2, COLD): 14 kg, 1 slot, value $24\n"
            "- Fig (0..2, COLD): 10 kg, 1 slot, value $19\n"
            "- Apple (0..3, ambient): 22 kg, 2 slots, value $28\n"
            "- Pear (0..3, ambient): 16 kg, 1 slot, value $20\n"
            "Maximize total market value (dollars) subject to weight <= 90 kg, slots <= 7, and cold bins <= 3.\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"max_value\": integer (dollars)\n"
            "- \"total_weight_kg\": integer (kg)\n"
            "- \"slots_used\": integer (slots)\n"
            "- \"cold_used\": integer (bins)"
        ),
        "response_fields": {"max_value": "int", "total_weight_kg": "int", "slots_used": "int", "cold_used": "int"},
        "spec": {"solver": "ex_rp_08"},
    },
    {
        "task_id": "ex-rp-09",
        "category": "resource_planning",
        "tier": 3,
        "partition": "practice",
        "maps_from": "rp-05",
        "title": "Bakery morning dual-limit mixer and oven plan",
        "prompt": (
            "Plan morning bakes with ONE mandatory expiring starter batch today.\n"
            "Caps: mixer time <= 45 min AND oven time <= 68 min.\n"
            "Targets: >= 36 total servings AND >= 14 savory servings.\n"
            "Integer batches:\n"
            "- Starter (MUST take ALL 1): 6 servings (0 savory), 5 min mixer, 10 min oven, $3\n"
            "- Focaccia (0..3): 8 servings (8 savory), 10 min mixer, 15 min oven, $7\n"
            "- Croissant (0..3): 10 servings (0 savory), 12 min mixer, 12 min oven, $8\n"
            "- Galette (0..3): 6 servings (6 savory), 8 min mixer, 14 min oven, $5\n"
            "Find the unique combination meeting >= 36 servings, >= 14 savory, mixer <= 45 min, oven <= 68 min at MINIMUM total cost.\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"min_cost\": integer (dollars)\n"
            "- \"focaccia\": integer (batches)\n"
            "- \"croissant\": integer (batches)\n"
            "- \"galette\": integer (batches)"
        ),
        "response_fields": {"min_cost": "int", "focaccia": "int", "croissant": "int", "galette": "int"},
        "spec": {"solver": "ex_rp_09"},
    },
    {
        "task_id": "ex-rp-10",
        "category": "resource_planning",
        "tier": 3,
        "partition": "practice",
        "maps_from": "rp-07",
        "title": "Weather-station dual-pulse solar battery bank",
        "prompt": (
            "A field weather station runs 24 hours off a 2400 Wh battery bank (starts full at 2400 Wh). "
            "Floor: bank must stay >= 480 Wh (20% SOC) at all checked moments.\n"
            "Original sensor draw was 80 Wh/h; REVISED cold snap adds +25% draw (multiply by 1.25 -> 100 Wh/h).\n"
            "Solar pulses (cap bank at 2400 Wh immediately when each pulse is credited):\n"
            "- Pulse 1 right after hour 6: +700 Wh\n"
            "- Pulse 2 right after hour 14: +600 Wh\n"
            "Check energy at hour 6 (before and after Pulse 1), hour 14 (before and after Pulse 2), and hour 24.\n"
            "Report total_draw_wh, min_wh_seen (lowest value among those checkpoints before clipping/ending), "
            "ending_wh at hour 24, and feasible (min_wh_seen >= 480).\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"total_draw_wh\": integer (Wh)\n"
            "- \"min_wh_seen\": integer (Wh)\n"
            "- \"ending_wh\": integer (Wh)\n"
            "- \"feasible\": boolean"
        ),
        "response_fields": {"total_draw_wh": "int", "min_wh_seen": "int", "ending_wh": "int", "feasible": "bool"},
        "spec": {"solver": "ex_rp_10"},
    },
    # ------------------------------------------------------------------
    # Category 3: multi_document_investigation (10 tasks: 1 tier-1, 4 tier-2, 5 tier-3)
    # Each has 8–12 realistic dated fictional records, revisions/reversals,
    # eligibility windows, near-match distractors, and/or missing proof.
    # ------------------------------------------------------------------
    {
        "task_id": "ex-md-01",
        "category": "multi_document_investigation",
        "tier": 1,
        "partition": "practice",
        "maps_from": "md-05",
        "title": "Seed library Lot B packet inventory",
        "prompt": (
            "Reconcile net usable packets on hand for Main Branch Lot B ONLY as of 2026-12-10 17:00.\n"
            "Rules: Count only signed Main Branch records for Lot B dated on or before 2026-12-10 17:00. "
            "A signed correction supersedes an older figure on the same slip only; a reversed checkout restores stock.\n"
            "In evidence_ids, cite ALL signed Main Branch Lot B records that affect the net total as of cutoff "
            "(include opening ledger, restock, original checkout, checkout reversal, typo correction, and moisture discard; "
            "exclude West Branch Lot B2 distractors, unsigned notes, and post-cutoff receipts).\n\n"
            "[DOC-01] 2026-12-01 09:00 | Signed Main Branch Ledger #SL-1: Lot B opening count = 120 packets.\n"
            "[DOC-02] 2026-12-02 11:00 | Signed West Branch Ledger #WB-9: Lot B2 opening count = 85 packets.\n"
            "[DOC-03] 2026-12-03 14:15 | Signed Main Branch Restock #SL-2: Added 40 packets to Lot B.\n"
            "[DOC-04] 2026-12-04 10:00 | Signed Main Branch Checkout #SL-3: Checked out 25 packets from Lot B.\n"
            "[DOC-05] 2026-12-05 15:30 | Signed Reversal #SL-3R: Full reversal of Checkout #SL-3 (25 Lot B packets returned unopened).\n"
            "[DOC-06] 2026-12-06 16:00 | Unsigned sticky note on drawer: \"Maybe borrowed 10 packets from Lot B?\"\n"
            "[DOC-07] 2026-12-07 09:30 | Signed Correction #SL-2C (supersedes quantity on #SL-2 only): Actual Lot B restock was 32 packets, not 40.\n"
            "[DOC-08] 2026-12-09 13:00 | Signed Main Branch Discard #SL-4: Discarded 14 damp packets from Lot B.\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"net_packets\": integer (packets)\n"
            "- \"has_unsigned_note\": boolean\n"
            "- \"evidence_ids\": array of strings (document IDs, order ignored)"
        ),
        "response_fields": {"net_packets": "int", "has_unsigned_note": "bool", "evidence_ids": "str_set"},
        "spec": {"solver": "ex_doc", "key": "ex-md-01"},
    },
    {
        "task_id": "ex-md-02",
        "category": "multi_document_investigation",
        "tier": 2,
        "partition": "practice",
        "maps_from": "md-05",
        "title": "Lumber co-op cedar board-feet ledger",
        "prompt": (
            "Calculate verified Cedar board-feet (bf) on hand in the Main Yard within the reporting window 2026-12-01 through 2026-12-10 inclusive.\n"
            "Rules: Exclude Pine (even with matching order number), voided/cancelled transfers that never moved wood (or reversed back fully), "
            "informal emails, and receipts dated after 2026-12-10. A signed correction replaces only the referenced line.\n"
            "In evidence_ids, cite ALL signed Cedar Main Yard records within 2026-12-01..2026-12-10 that contribute to or cancel/adjust the balance "
            "(exclude Pine distractors, post-window receipts, and informal emails).\n\n"
            "[DOC-01] 2026-12-01 08:00 | Signed Yard Tally #Y-10: Cedar opening stock = 500 bf.\n"
            "[DOC-02] 2026-12-02 10:30 | Signed Sale Slip #C4: Sold 120 bf of Cedar.\n"
            "[DOC-03] 2026-12-02 11:00 | Signed Sale Slip #P4: Sold 90 bf of Pine (order #C4 neighbor batch).\n"
            "[DOC-04] 2026-12-03 13:00 | Signed Transfer #T-2: Moved 80 bf of Cedar to Annex.\n"
            "[DOC-05] 2026-12-04 14:20 | Signed Return #C4-RET: Returned 30 bf of undamaged Cedar from #C4 to Main Yard.\n"
            "[DOC-06] 2026-12-05 09:00 | Signed Transfer Reversal #T-2R: Full cancellation of #T-2; all 80 bf Cedar remained in Main Yard.\n"
            "[DOC-07] 2026-12-06 16:40 | Signed Tally Correction #Y-10C: Supersedes #Y-10 opening count; actual Cedar opening was 480 bf.\n"
            "[DOC-08] 2026-12-08 15:00 | Informal email: \"I think we still have about 420 bf cedar left.\"\n"
            "[DOC-09] 2026-12-11 09:00 | Signed Delivery #D-9: Received 100 bf Cedar (post-window, outside Dec 01–Dec 10).\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"cedar_bf\": integer (board-feet)\n"
            "- \"excluded_post_window_count\": integer (records)\n"
            "- \"evidence_ids\": array of strings (document IDs, order ignored)"
        ),
        "response_fields": {"cedar_bf": "int", "excluded_post_window_count": "int", "evidence_ids": "str_set"},
        "spec": {"solver": "ex_doc", "key": "ex-md-02"},
    },
    {
        "task_id": "ex-md-03",
        "category": "multi_document_investigation",
        "tier": 2,
        "partition": "practice",
        "maps_from": "md-05",
        "title": "Ceramics studio stoneware clay-bag audit",
        "prompt": (
            "Compute verified stoneware clay bags on hand at Main Studio as of 2026-12-15 17:00.\n"
            "Rules: Count only signed Main Studio stoneware records dated <= 2026-12-15 17:00. "
            "Voided duplicates do not count; exclude Annex studio, porcelain clay, and unsigned chalkboard notes.\n"
            "In evidence_ids, cite ALL valid non-voided signed Main Studio stoneware records on or before cutoff "
            "(include opening count, draws, restock, and return; exclude voided duplicates, porcelain/Annex distractors, "
            "unsigned notes, and post-cutoff slips).\n\n"
            "[DOC-01] 2026-12-01 09:00 | Signed Main Studio Inventory #CS-1: Stoneware opening = 60 bags.\n"
            "[DOC-02] 2026-12-03 10:00 | Signed Main Studio Inventory #CP-1: Porcelain opening = 25 bags.\n"
            "[DOC-03] 2026-12-05 14:00 | Signed Kiln Room Draw #KD-1: Pulled 18 stoneware bags for Main Studio class.\n"
            "[DOC-04] 2026-12-05 14:05 | Duplicate Slip #KD-1-DUP (VOIDED): Pulled 18 stoneware bags (double-entered, stamped VOID).\n"
            "[DOC-05] 2026-12-07 11:30 | Signed Annex Transfer #AX-4: Annex received 12 stoneware bags from vendor (Annex stock only).\n"
            "[DOC-06] 2026-12-09 16:00 | Signed Restock #RS-5: Vendor delivered 24 stoneware bags to Main Studio.\n"
            "[DOC-07] 2026-12-11 12:00 | Signed Return #RS-5R: Returned 5 cracked stoneware bags from #RS-5 to vendor.\n"
            "[DOC-08] 2026-12-14 15:00 | Unsigned chalkboard note: \"Took 4 bags maybe?\"\n"
            "[DOC-09] 2026-12-16 09:00 | Signed Draw #KD-2: Pulled 10 stoneware bags (after Dec 15 17:00 cutoff).\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"stoneware_bags\": integer (bags)\n"
            "- \"voided_duplicate_count\": integer (slips)\n"
            "- \"evidence_ids\": array of strings (document IDs, order ignored)"
        ),
        "response_fields": {"stoneware_bags": "int", "voided_duplicate_count": "int", "evidence_ids": "str_set"},
        "spec": {"solver": "ex_doc", "key": "ex-md-03"},
    },
    {
        "task_id": "ex-md-04",
        "category": "multi_document_investigation",
        "tier": 2,
        "partition": "practice",
        "maps_from": "new_missing_window",
        "title": "Boathouse kayak deposit refund audit",
        "prompt": (
            "Boathouse refund rule for renter R. Lin (kayak #K-14, rented 2026-11-10 10:00 PST): "
            "Approve \"refund_approved\" ONLY if ALL THREE exist: (a) signed deposit receipt, (b) signed undamaged check-in "
            "dated within 48 hours of checkout (<= 2026-11-12 10:00 PST; convert UTC to PST by subtracting 8 h), "
            "and (c) zero unpaid damage/late fee. Otherwise return \"insufficient_evidence\" if proof is missing, or \"denied\" if a fee/late violation is verified.\n"
            "In evidence_ids, cite ALL signed/official records for R. Lin's Nov 10 #K-14 rental "
            "(deposit receipt, fee adjustment, automated gate scan, manager note on missing check-in form, and refund request; "
            "(exclude R. Lim distractors, prior-month rentals, and unsigned dock notes).\n\n"
            "[DOC-01] 2026-10-10 10:00 PST | Signed Deposit Receipt #D-110: R. Lin paid $100 for kayak #K-14 (October rental, closed).\n"
            "[DOC-02] 2026-11-10 10:00 PST | Signed Deposit Receipt #D-204: R. Lin paid $120 deposit for kayak #K-14.\n"
            "[DOC-03] 2026-11-10 10:15 PST | Signed Deposit Receipt #D-205: R. Lim paid $120 deposit for kayak #K-18.\n"
            "[DOC-04] 2026-11-11 09:00 PST | Signed Fee Adjustment #F-12: $15 late-return fee waived; balance owed $0 on #D-204.\n"
            "[DOC-05] 2026-11-11 16:00 PST | Signed Paddle Fee #F-13: $20 paddle replacement charged to R. Lim (#D-205).\n"
            "[DOC-06] 2026-11-12 14:30 UTC | Automated Gate Sensor #G-7 (signed export): Kayak #K-14 tag scanned back at dock (06:30 PST Nov 12, inside 48 h).\n"
            "[DOC-07] 2026-11-12 07:00 PST | Unsigned sticky note on rack: \"K-14 looked okay.\"\n"
            "[DOC-08] 2026-11-12 09:30 PST | Signed Manager Note #M-9: Staff did NOT complete the signed undamaged hull check-in form for #K-14 yet.\n"
            "[DOC-09] 2026-11-12 18:00 PST | Signed Refund Request #RR-4: R. Lin requests $120 deposit refund on #D-204.\n"
            "[DOC-10] 2026-11-13 08:00 PST | Informal email from neighbor: \"I saw R. Lin bring the boat back early.\"\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"verdict\": string (one of refund_approved, insufficient_evidence, denied)\n"
            "- \"deposit_amount_usd\": integer (dollars)\n"
            "- \"missing_item\": string (one of none, deposit_receipt, signed_checkin_form, fee_waiver)\n"
            "- \"evidence_ids\": array of strings (document IDs, order ignored)"
        ),
        "response_fields": {
            "verdict": "str", "deposit_amount_usd": "int",
            "missing_item": "str", "evidence_ids": "str_set",
        },
        "spec": {"solver": "ex_doc", "key": "ex-md-04"},
    },
    {
        "task_id": "ex-md-05",
        "category": "multi_document_investigation",
        "tier": 2,
        "partition": "practice",
        "maps_from": "new_serial_revision",
        "title": "Radio club repeater RPT-204 service audit",
        "prompt": (
            "Determine the verified firmware version, operational status, and confirmed install date (YYYY-MM-DD) for repeater serial RPT-204 ONLY "
            "as of 2026-12-12 18:00.\n"
            "Rules: Exclude RPT-204B distractors, cancelled swap orders, post-cutoff logs, and informal chat rumors. "
            "A newer signed test/patch supersedes an older entry on RPT-204 only.\n"
            "In evidence_ids, cite ALL signed RPT-204 records dated <= 2026-12-12 18:00 "
            "(include initial bench log, patch tickets, swap order, swap cancellation, and install signoff).\n\n"
            "[DOC-01] 2026-12-01 09:00 | Signed Bench Log #BL-1: RPT-204 running firmware v2.1; passed receive check.\n"
            "[DOC-02] 2026-12-02 10:00 | Signed Bench Log #BL-2: RPT-204B running firmware v3.0; installed at Hill Site.\n"
            "[DOC-03] 2026-12-04 11:00 | Signed Patch Ticket #PT-5: Upgraded RPT-204 from v2.1 to v2.3.\n"
            "[DOC-04] 2026-12-05 14:00 | Signed Swap Order #SW-8: Planned swap of RPT-204 with spare RPT-209.\n"
            "[DOC-05] 2026-12-06 08:30 | Signed Swap Cancellation #SW-8C: Cancelled #SW-8; RPT-204 stayed assigned.\n"
            "[DOC-06] 2026-12-07 12:00 | Club chat rumor: \"Someone flashed RPT-204 to v3.0 last night.\"\n"
            "[DOC-07] 2026-12-08 15:00 | Signed Patch Ticket #PT-9: Upgraded RPT-204 from v2.3 to v2.4.\n"
            "[DOC-08] 2026-12-09 16:00 | Signed Install Signoff #IS-3: RPT-204 (v2.4) mounted at Ridge Site and verified online.\n"
            "[DOC-09] 2026-12-10 10:00 | Signed Patch Ticket #PT-10: RPT-204B patched to v3.1.\n"
            "[DOC-10] 2026-12-14 09:00 | Signed Patch Ticket #PT-11: RPT-204 upgraded to v2.5 (after Dec 12 cutoff).\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"firmware_version\": string (format: v followed by major.minor digits)\n"
            "- \"status\": string (one of online, offline, swapped)\n"
            "- \"install_date\": string (YYYY-MM-DD)\n"
            "- \"evidence_ids\": array of strings (document IDs, order ignored)"
        ),
        "response_fields": {
            "firmware_version": "str", "status": "str",
            "install_date": "str", "evidence_ids": "str_set",
        },
        "spec": {"solver": "ex_doc", "key": "ex-md-05"},
    },
    {
        "task_id": "ex-md-06",
        "category": "multi_document_investigation",
        "tier": 3,
        "partition": "practice",
        "maps_from": "md-05",
        "title": "Coffee roastery green-bean Lot K-1 balance",
        "prompt": (
            "Calculate net verified green-bean kilograms on hand at the Roastery for Lot K-1 ONLY as of 2026-12-18 18:00.\n"
            "Rules: Exclude Lot K-10 and Lot K-2 distractors, unsigned notes, and post-cutoff receipts. "
            "Apply signed roast cancellations, partial transfer reversals, and weight corrections strictly to Lot K-1.\n"
            "In evidence_ids, cite ALL signed Roastery Lot K-1 records dated <= 2026-12-18 18:00 that affect or reverse the Lot K-1 balance.\n\n"
            "[DOC-01] 2026-12-01 08:00 | Signed Intake #IN-1: Lot K-1 opening weight = 300 kg.\n"
            "[DOC-02] 2026-12-02 09:00 | Signed Intake #IN-2: Lot K-10 opening weight = 250 kg.\n"
            "[DOC-03] 2026-12-03 10:00 | Signed Roast Draw #RD-1: Pulled 60 kg from Lot K-1.\n"
            "[DOC-04] 2026-12-04 11:00 | Signed Roast Cancel #RD-1C: Cancelled #RD-1; all 60 kg returned unroasted to Lot K-1.\n"
            "[DOC-05] 2026-12-06 13:00 | Signed Roast Draw #RD-2: Roasted 45 kg from Lot K-1.\n"
            "[DOC-06] 2026-12-07 14:00 | Signed Roast Draw #RD-3: Roasted 30 kg from Lot K-2.\n"
            "[DOC-07] 2026-12-09 15:00 | Signed Transfer #TR-4: Sent 80 kg of Lot K-1 to Downtown Cafe.\n"
            "[DOC-08] 2026-12-11 16:00 | Signed Partial Reversal #TR-4R: Cafe rejected 25 kg of #TR-4; 25 kg returned to Roastery Lot K-1.\n"
            "[DOC-09] 2026-12-13 12:00 | Signed Moisture Loss Log #ML-1: Adjusted Lot K-1 down by 12 kg.\n"
            "[DOC-10] 2026-12-19 08:00 | Signed Intake #IN-5: Added 50 kg to Lot K-1 (after Dec 18 cutoff).\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"lot_k1_kg\": integer (kg)\n"
            "- \"reversal_doc_count\": integer (signed reversal/cancel records on Lot K-1)\n"
            "- \"evidence_ids\": array of strings (document IDs, order ignored)"
        ),
        "response_fields": {"lot_k1_kg": "int", "reversal_doc_count": "int", "evidence_ids": "str_set"},
        "spec": {"solver": "ex_doc", "key": "ex-md-06"},
    },
    {
        "task_id": "ex-md-07",
        "category": "multi_document_investigation",
        "tier": 3,
        "partition": "practice",
        "maps_from": "new_window_reconcile",
        "title": "Library archive grant GR-22A reimbursement",
        "prompt": (
            "Compute total ELIGIBLE reimbursement dollars for grant code GR-22A within the inclusive invoice window "
            "2026-11-05 through 2026-11-20.\n"
            "Rules: Count only signed vendor invoices (not quotes!) charged to GR-22A with invoice date in 2026-11-05..2026-11-20 inclusive. "
            "Apply signed credit memos and shipping reversals tied to eligible GR-22A invoices. Exclude GR-22B, out-of-window invoices, quotes, and unsigned slips.\n"
            "In evidence_ids, cite ALL signed invoices, credit memos, shipping charges, and fee reversals for GR-22A inside the eligible window (exclude quotes, "
            "unsigned slips, wrong-grant items, and out-of-window invoices).\n\n"
            "[DOC-01] 2026-11-01 | Vendor Quote #Q-1 (NOT an invoice): GR-22A microfiche reels quoted $500.\n"
            "[DOC-02] 2026-11-06 | Signed Invoice #IV-101 (GR-22A): Microfiche reels $480.\n"
            "[DOC-03] 2026-11-07 | Signed Invoice #IV-102 (GR-22B): Shelving brackets $200.\n"
            "[DOC-04] 2026-11-10 | Signed Credit Memo #CM-11 (applies to #IV-101, GR-22A): Damaged reel credit -$55.\n"
            "[DOC-05] 2026-11-12 | Signed Invoice #IV-103 (GR-22A): Archival sleeves $190.\n"
            "[DOC-06] 2026-11-13 | Signed Shipping Charge #SC-4 (GR-22A, on #IV-103): Express fee $40.\n"
            "[DOC-07] 2026-11-15 | Signed Fee Reversal #SC-4R (GR-22A, on #SC-4): Full refund of $40 express fee.\n"
            "[DOC-08] 2026-11-17 | Unsigned petty-cash slip (GR-22A): \"Labels $25 — receipt lost.\"\n"
            "[DOC-09] 2026-11-19 | Signed Invoice #IV-104 (GR-22A): Reader bulb kit $130.\n"
            "[DOC-10] 2026-11-22 | Signed Invoice #IV-105 (GR-22A): Rush binder $85 (outside window, after Nov 20).\n"
            "[DOC-11] 2026-11-04 | Signed Invoice #IV-100 (GR-22A): Prep folder set $60 (outside window, before Nov 05).\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"eligible_usd\": integer (dollars)\n"
            "- \"excluded_out_of_window_count\": integer (GR-22A invoices outside Nov 05–Nov 20)\n"
            "- \"unsigned_item_excluded\": boolean\n"
            "- \"evidence_ids\": array of strings (document IDs, order ignored)"
        ),
        "response_fields": {
            "eligible_usd": "int", "excluded_out_of_window_count": "int",
            "unsigned_item_excluded": "bool", "evidence_ids": "str_set",
        },
        "spec": {"solver": "ex_doc", "key": "ex-md-07"},
    },
    {
        "task_id": "ex-md-08",
        "category": "multi_document_investigation",
        "tier": 3,
        "partition": "practice",
        "maps_from": "md-05",
        "title": "Bicycle co-op 26-inch inner tube inventory",
        "prompt": (
            "Compute verified 26-inch INNER TUBES on hand at the Commuter Hub as of 2026-12-16 17:00.\n"
            "Rules: Count only non-voided signed Commuter Hub records for 26-inch inner tubes dated <= 2026-12-16 17:00. "
            "Exclude 700c tubes, 26-inch outer tires, unsigned tallies, voided duplicates, and post-cutoff deliveries.\n"
            "In evidence_ids, cite ALL valid non-voided signed Commuter Hub 26-inch inner tube records dated <= 2026-12-16 17:00 "
            "(include opening count, donations, corrections, swaps, partial reversals, and write-offs).\n\n"
            "[DOC-01] 2026-12-01 09:00 | Signed Hub Count #BH-1: 26-inch inner tubes = 90.\n"
            "[DOC-02] 2026-12-02 10:00 | Signed Hub Count #BH-2: 700c inner tubes = 70.\n"
            "[DOC-03] 2026-12-03 11:00 | Signed Donation #DN-5: 35 26-inch inner tubes received.\n"
            "[DOC-04] 2026-12-04 12:00 | Signed Correction #DN-5C: Supersedes #DN-5 count; actual donation was 28 26-inch inner tubes.\n"
            "[DOC-05] 2026-12-06 14:00 | Signed Bulk Swap #BS-2: Sent 40 26-inch inner tubes to South Shop.\n"
            "[DOC-06] 2026-12-07 15:00 | Duplicate Slip #BS-2-DUP (VOIDED): Sent 40 26-inch inner tubes (stamped VOID).\n"
            "[DOC-07] 2026-12-08 16:00 | Signed Partial Reversal #BS-2R: South Shop returned 14 of the 26-inch inner tubes from #BS-2.\n"
            "[DOC-08] 2026-12-10 10:30 | Signed Intake #OT-1: Received 20 26-inch outer tires.\n"
            "[DOC-09] 2026-12-12 13:00 | Signed Write-Off #WO-3: Discarded 9 dry-rotted 26-inch inner tubes.\n"
            "[DOC-10] 2026-12-14 15:00 | Unsigned counter tally sheet: \"About 85 tubes left.\"\n"
            "[DOC-11] 2026-12-17 09:00 | Signed Delivery #DL-8: Received 24 26-inch inner tubes (after Dec 16 cutoff).\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"tubes_26in\": integer (tubes)\n"
            "- \"writeoff_count\": integer (tubes discarded)\n"
            "- \"evidence_ids\": array of strings (document IDs, order ignored)"
        ),
        "response_fields": {"tubes_26in": "int", "writeoff_count": "int", "evidence_ids": "str_set"},
        "spec": {"solver": "ex_doc", "key": "ex-md-08"},
    },
    {
        "task_id": "ex-md-09",
        "category": "multi_document_investigation",
        "tier": 3,
        "partition": "practice",
        "maps_from": "new_conflict_missing",
        "title": "Observatory Dome 1 shutter clearance audit",
        "prompt": (
            "Audit whether Observatory Dome 1 is CLEARED to open for night observing as of 2026-12-15 17:00 PST (UTC-8).\n"
            "Rules: Dome 1 is cleared ONLY when BOTH a signed motor calibration after repair AND a signed manual lock-check signoff "
            "exist for Dome 1 (exclude Dome 2 distractors, cancelled visits, superseded memos, and informal rumors). "
            "Convert UTC timestamps to PST by subtracting 8 hours.\n"
            "In evidence_ids, cite ALL non-superseded signed Dome 1 records dated <= 2026-12-15 17:00 PST that establish the repair, "
            "cancelled visit, calibration, and missing lock check (include the initial fault log, tech dispatch, cancellation, repair ticket, calibration, "
            "and duty officer note on missing lock check).\n\n"
            "[DOC-01] 2026-12-12 09:00 PST | Signed Fault Log #FL-1: Dome 1 shutter jammed on north rail.\n"
            "[DOC-02] 2026-12-12 11:00 PST | Signed Fault Log #FL-2: Dome 2 shutter belt replaced and cleared.\n"
            "[DOC-03] 2026-12-12 13:00 PST | Informal email guess: \"Probably just frost on Dome 1.\"\n"
            "[DOC-04] 2026-12-13 08:00 PST | Signed Tech Dispatch #TD-3: Scheduled vendor visit for Dome 1 on Dec 13.\n"
            "[DOC-05] 2026-12-13 10:00 PST | Signed Cancellation #TD-3C: Vendor visit #TD-3 cancelled; no work done Dec 13.\n"
            "[DOC-06] 2026-12-14 21:00 UTC | Signed Repair Ticket #RT-8: Dome 1 roller bracket replaced (13:00 PST Dec 14).\n"
            "[DOC-07] 2026-12-14 23:15 UTC | Signed Calibration Log #CL-4: Dome 1 drive motor calibrated post-repair (15:15 PST Dec 14).\n"
            "[DOC-08] 2026-12-14 16:00 PST | Signed Lock Check #LC-9: Dome 2 manual lock check PASSED.\n"
            "[DOC-09] 2026-12-15 10:00 PST | Signed Duty Officer Note #DO-2: Dome 1 post-repair manual lock-check signoff is STILL MISSING.\n"
            "[DOC-10] 2026-12-15 12:00 PST | Unsigned whiteboard note: \"Dome 1 good to go!\"\n"
            "[DOC-11] 2026-12-15 14:00 PST | Outdated preliminary memo (superseded by #CL-4): \"Dome 1 motor still uncalibrated.\"\n"
            "[DOC-12] 2026-12-16 02:00 UTC | Signed Weather Log #WL-1: Clear skies forecast (18:00 PST Dec 15, after cutoff).\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"cleared\": boolean\n"
            "- \"missing_proof\": string (one of none, motor_calibration, manual_lock_check, roller_repair)\n"
            "- \"last_verified_pst\": string (24-hour PST time HH:MM of the latest signed post-repair Dome 1 technical completion)\n"
            "- \"evidence_ids\": array of strings (document IDs, order ignored)"
        ),
        "response_fields": {
            "cleared": "bool", "missing_proof": "str",
            "last_verified_pst": "str", "evidence_ids": "str_set",
        },
        "spec": {"solver": "ex_doc", "key": "ex-md-09"},
    },
    {
        "task_id": "ex-md-10",
        "category": "multi_document_investigation",
        "tier": 3,
        "partition": "practice",
        "maps_from": "md-05",
        "title": "Print-shop quarterly Ream-80g paper audit",
        "prompt": (
            "Audit verified Ream-80g paper stock on hand at Main Shop within fiscal window 2026-10-01 through 2026-12-15 inclusive.\n"
            "Rules: Count only signed Main Shop Ream-80g records dated in 2026-10-01..2026-12-15 inclusive. "
            "Exclude Ream-100g, West Annex stock, unsigned pallet notes, and out-of-window orders. "
            "An unsigned or missing disposal slip means that batch is NOT deducted from verified stock — flag unverified_disposal_pending: true.\n"
            "In evidence_ids, cite ALL signed Main Shop Ream-80g records inside 2026-10-01..2026-12-15 (include opening count, purchases, "
            "credit addendum, transfer, transfer reversal, signed write-off, and manager note about the missing disposal slip).\n\n"
            "[DOC-01] 2026-10-01 | Signed Main Shop Audit #PA-1: Opening Ream-80g = 200 reams.\n"
            "[DOC-02] 2026-10-08 | Signed West Annex Audit #WA-1: West Annex Ream-80g = 110 reams.\n"
            "[DOC-03] 2026-10-15 | Signed Purchase #PO-11 (Main Shop): Received 120 reams Ream-80g.\n"
            "[DOC-04] 2026-10-20 | Signed Purchase #PO-12 (Main Shop): Received 80 reams Ream-100g.\n"
            "[DOC-05] 2026-11-02 | Signed Credit Addendum #PO-11C (supersedes #PO-11 quantity): Actual delivery was 108 reams Ream-80g.\n"
            "[DOC-06] 2026-11-10 | Signed Transfer #TR-7 (Main Shop): Sent 50 reams Ream-80g to Event Desk.\n"
            "[DOC-07] 2026-11-14 | Signed Reversal #TR-7R (Main Shop): Full cancellation; 50 reams Ream-80g returned to Main Shop.\n"
            "[DOC-08] 2026-11-22 | Signed Spoilage Write-Off #SP-3 (Main Shop): Removed 18 water-spotted reams Ream-80g.\n"
            "[DOC-09] 2026-12-01 | Unsigned pallet sticky note: \"Set aside 12 reams?\"\n"
            "[DOC-10] 2026-12-08 | Signed Manager Note #MN-6 (Main Shop): 15 damaged Ream-80g reams await signed disposal slip (NOT yet written off).\n"
            "[DOC-11] 2026-12-18 | Signed Purchase #PO-19 (Main Shop): Received 60 reams Ream-80g (outside window, after Dec 15).\n"
            "[DOC-12] 2026-09-28 | Signed Purchase #PO-09 (Main Shop): Received 40 reams Ream-80g (outside window, before Oct 01).\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"verified_reams_80g\": integer (reams)\n"
            "- \"unverified_disposal_pending\": boolean\n"
            "- \"out_of_window_count\": integer (Main Shop Ream-80g orders outside Oct 01–Dec 15)\n"
            "- \"evidence_ids\": array of strings (document IDs, order ignored)"
        ),
        "response_fields": {
            "verified_reams_80g": "int",
            "unverified_disposal_pending": "bool",
            "out_of_window_count": "int",
            "evidence_ids": "str_set",
        },
        "spec": {"solver": "ex_doc", "key": "ex-md-10"},
    },
]


def extension_public_tasks() -> list[dict[str, Any]]:
    """Return solution-free public extension task dicts (no solver specs or mappings)."""
    return [
        {
            "task_id": t["task_id"],
            "category": t["category"],
            "tier": t["tier"],
            "partition": t["partition"],
            "title": t["title"],
            "prompt": t["prompt"],
            "response_fields": dict(t["response_fields"]),
        }
        for t in EXTENSION_TASKS
    ]


def extension_canonical_json() -> str:
    payload = {"pilot_version": EXTENSION_VERSION, "tasks": extension_public_tasks()}
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def extension_tasks_sha256() -> str:
    return hashlib.sha256(extension_canonical_json().encode("utf-8")).hexdigest()


def extension_task_categories() -> list[str]:
    return sorted({t["category"] for t in EXTENSION_TASKS})
