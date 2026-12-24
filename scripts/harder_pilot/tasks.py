"""Versioned 30-task public practice benchmark definitions (no solutions in prompts).

All tasks are synthetic local preparedness scenarios marked partition="practice".
Unseen transfer / heldout exams are intentionally excluded from this repository.
"""

from __future__ import annotations

import hashlib
import itertools
import json
from typing import Any

from . import PILOT_VERSION

# Public task specifications. Every prompt gives clear task instructions and
# type-only key instructions (zero JSON examples or copyable answer values).
TASKS: list[dict[str, Any]] = [
    # ------------------------------------------------------------------
    # Category 1: advanced_reasoning (10 tasks: 2 tier-1, 5 tier-2, 3 tier-3)
    # ------------------------------------------------------------------
    {
        "task_id": "ar-01",
        "category": "advanced_reasoning",
        "tier": 1,
        "partition": "practice",
        "title": "Radio watch shift assignment",
        "prompt": (
            "Assign four operators (A, B, C, D) to four distinct six-hour radio shifts: "
            "00, 06, 12, and 18 (in that chronological order).\n"
            "Constraints:\n"
            "1. A cannot take shift 00 or shift 18.\n"
            "2. B must take a shift earlier than C.\n"
            "3. D must take the shift immediately after A (next slot in 00, 06, 12, 18).\n"
            "4. C cannot take shift 12.\n"
            "5. D cannot take shift 18.\n\n"
            "Return ONLY a JSON object with these keys and types (values are operator letters A, B, C, or D):\n"
            "- \"00\": string\n"
            "- \"06\": string\n"
            "- \"12\": string\n"
            "- \"18\": string"
        ),
        "response_fields": {"00": "str", "06": "str", "12": "str", "18": "str"},
        "spec": {"solver": "radio_shifts"},
    },
    {
        "task_id": "ar-02",
        "category": "advanced_reasoning",
        "tier": 1,
        "partition": "practice",
        "title": "Workshop bench lineup",
        "prompt": (
            "Five technicians (Eli, Fay, Gus, Han, Ira) each occupy one distinct bench numbered 1 through 5 in a straight row.\n"
            "Constraints:\n"
            "1. Fay sits immediately to the left of Eli (bench[Fay] + 1 = bench[Eli]).\n"
            "2. Gus sits on an end bench (1 or 5), and is NOT adjacent to Eli.\n"
            "3. Han sits on bench 3.\n"
            "4. Ira sits somewhere to the left of Gus (bench[Ira] < bench[Gus]).\n\n"
            "Return ONLY a JSON object with these keys and types (values are technician names):\n"
            "- \"bench_1\": string\n"
            "- \"bench_2\": string\n"
            "- \"bench_3\": string\n"
            "- \"bench_4\": string\n"
            "- \"bench_5\": string"
        ),
        "response_fields": {"bench_1": "str", "bench_2": "str", "bench_3": "str", "bench_4": "str", "bench_5": "str"},
        "spec": {"solver": "bench_lineup"},
    },
    {
        "task_id": "ar-03",
        "category": "advanced_reasoning",
        "tier": 2,
        "partition": "practice",
        "title": "Repair DAG with shared torque wrench",
        "prompt": (
            "Six integer-hour repair tasks (T1..T6) run on two identical crews starting at hour 0 (non-preemptive).\n"
            "Durations and prerequisites (must finish before start):\n"
            "- T1: 2 h, no prereq\n"
            "- T2: 3 h, prereq T1\n"
            "- T3: 4 h, prereq T1\n"
            "- T4: 3 h, prereq T3\n"
            "- T5: 2 h, prereq T2\n"
            "- T6: 1 h, prereqs T4 and T5\n"
            "Extra constraint: T2 and T4 both require the single torque wrench, so they cannot overlap "
            "(either end(T2) <= start(T4) or end(T4) <= start(T2)).\n"
            "Among all minimum-makespan schedules where T2 runs before T4, what are the minimum makespan, "
            "the start hour of T4, and the start hour of T6?\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"makespan_h\": integer (hours)\n"
            "- \"t4_start_h\": integer (hour)\n"
            "- \"t6_start_h\": integer (hour)"
        ),
        "response_fields": {"makespan_h": "int", "t4_start_h": "int", "t6_start_h": "int"},
        "spec": {"solver": "dag_torque_wrench"},
    },
    {
        "task_id": "ar-04",
        "category": "advanced_reasoning",
        "tier": 2,
        "partition": "practice",
        "title": "Shutoff valve witness deduction",
        "prompt": (
            "Exactly ONE valve among (V1, V2, V3, V4) was shut off on exactly ONE day among (Mon, Tue, Wed, Thu).\n"
            "Four witnesses each make two statements. Exactly two witnesses tell the truth on BOTH statements, "
            "and exactly two witnesses lie on BOTH statements.\n"
            "- Mara: \"The valve was V2 or V4.\" AND \"It happened on Mon or Tue.\"\n"
            "- Dev: \"The valve was NOT V2.\" AND \"It happened on Wed.\"\n"
            "- Jin: \"The valve was V3 or V4.\" AND \"It did NOT happen on Thu.\"\n"
            "- Omar: \"The valve was V1 or V2.\" AND \"It happened on Mon or Thu.\"\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"valve\": string (one of V1, V2, V3, V4)\n"
            "- \"day\": string (one of Mon, Tue, Wed, Thu)\n"
            "- \"truth_tellers\": array of strings (the two witness names, order ignored)"
        ),
        "response_fields": {"valve": "str", "day": "str", "truth_tellers": "str_set"},
        "spec": {"solver": "valve_witnesses"},
    },
    {
        "task_id": "ar-05",
        "category": "advanced_reasoning",
        "tier": 2,
        "partition": "practice",
        "title": "Relay tower frequency assignment",
        "prompt": (
            "Assign each of five radio towers (North, East, South, West, Hub) a frequency from {F1, F2, F3}.\n"
            "Constraints:\n"
            "1. Adjacent pairs that must use DIFFERENT frequencies: (Hub, North), (Hub, East), (Hub, South), "
            "(Hub, West), (North, East), (East, South), (South, West).\n"
            "2. Hub uses F1.\n"
            "3. North uses F2.\n"
            "4. West does NOT use the same frequency as North.\n"
            "5. Exactly two towers use F2, exactly two use F3, and one uses F1.\n\n"
            "Return ONLY a JSON object with these keys and types (each value is F1, F2, or F3):\n"
            "- \"North\": string\n"
            "- \"East\": string\n"
            "- \"South\": string\n"
            "- \"West\": string\n"
            "- \"Hub\": string"
        ),
        "response_fields": {"North": "str", "East": "str", "South": "str", "West": "str", "Hub": "str"},
        "spec": {"solver": "relay_coloring"},
    },
    {
        "task_id": "ar-06",
        "category": "advanced_reasoning",
        "tier": 2,
        "partition": "practice",
        "title": "River skiff transfer with weight and hazard rules",
        "prompt": (
            "An operator and four crates — Battery (35 kg), Bleach (20 kg), Grain (25 kg), Pump (40 kg) — "
            "must all move from the West bank to the East bank using one skiff.\n"
            "Rules:\n"
            "1. The operator must row every trip and always stays with the skiff.\n"
            "2. Besides the operator, the skiff carries AT MOST 2 crates and AT MOST 55 kg of cargo.\n"
            "3. Whenever the operator is on the opposite bank, Bleach CANNOT be left with Grain, "
            "and Battery CANNOT be left with Bleach.\n"
            "Find these properties shared by ALL minimum-crossing solutions (West→East counts 1, East→West counts 1):\n"
            "- min_trips: minimum total one-way crossings.\n"
            "- bleach_on_first_trip: true if Bleach must be on the very first trip (West→East).\n"
            "- bleach_returned: true if Bleach must be carried back East→West on some return trip.\n"
            "- pump_crosses_alone: true if Pump must cross without any other crate.\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"min_trips\": integer\n"
            "- \"bleach_on_first_trip\": boolean\n"
            "- \"bleach_returned\": boolean\n"
            "- \"pump_crosses_alone\": boolean"
        ),
        "response_fields": {
            "min_trips": "int",
            "bleach_on_first_trip": "bool",
            "bleach_returned": "bool",
            "pump_crosses_alone": "bool",
        },
        "spec": {"solver": "river_skiff"},
    },
    {
        "task_id": "ar-07",
        "category": "advanced_reasoning",
        "tier": 2,
        "partition": "practice",
        "title": "Gate keypad code deduction",
        "prompt": (
            "A 4-digit gate code uses four DISTINCT digits from {1, 2, 3, 4, 5, 6, 7} (positions d1 d2 d3 d4).\n"
            "For each guess below, exact = count of digits in the right position, misplaced = count of digits "
            "present in the code but in a different position:\n"
            "- Guess 1234: exact 0, misplaced 2\n"
            "- Guess 3456: exact 0, misplaced 2\n"
            "- Guess 5671: exact 1, misplaced 1\n"
            "- Guess 2745: exact 0, misplaced 2\n"
            "- Guess 6137: exact 1, misplaced 2\n"
            "Extra constraint: d1 > d4 and d2 is odd.\n\n"
            "Return ONLY a JSON object with these keys and types (each value is a single integer digit 1..7):\n"
            "- \"d1\": integer\n"
            "- \"d2\": integer\n"
            "- \"d3\": integer\n"
            "- \"d4\": integer"
        ),
        "response_fields": {"d1": "int", "d2": "int", "d3": "int", "d4": "int"},
        "spec": {"solver": "keypad_code"},
    },
    {
        "task_id": "ar-08",
        "category": "advanced_reasoning",
        "tier": 3,
        "partition": "practice",
        "title": "Three-day clinic roster with cooldown",
        "prompt": (
            "Three medics (Rina, Tomas, Sal) staff 6 clinic slots across 3 days: "
            "d1_am, d1_pm, d2_am, d2_pm, d3_am, d3_pm.\n"
            "Constraints:\n"
            "1. Each medic works EXACTLY 2 slots total, and never both slots on the same day.\n"
            "2. Cooldown: whoever works d1_pm cannot work d2_am; whoever works d2_pm cannot work d3_am.\n"
            "3. Tomas is unavailable on d1_am and d2_pm.\n"
            "4. Rina works d1_am.\n"
            "5. Sal does NOT work d3_pm.\n"
            "6. Sal works d2_am.\n\n"
            "Return ONLY a JSON object with these keys and types (each value is a medic name):\n"
            "- \"d1_am\": string\n"
            "- \"d1_pm\": string\n"
            "- \"d2_am\": string\n"
            "- \"d2_pm\": string\n"
            "- \"d3_am\": string\n"
            "- \"d3_pm\": string"
        ),
        "response_fields": {"d1_am": "str", "d1_pm": "str", "d2_am": "str", "d2_pm": "str", "d3_am": "str", "d3_pm": "str"},
        "spec": {"solver": "clinic_roster"},
    },
    {
        "task_id": "ar-09",
        "category": "advanced_reasoning",
        "tier": 3,
        "partition": "practice",
        "title": "Cistern overflow state propagation",
        "prompt": (
            "Simulate a deterministic 3-step cistern surge transfer starting from:\n"
            "- Tank A: 90 L (capacity 100 L)\n"
            "- Tank B: 60 L (capacity 80 L)\n"
            "- Tank C: 30 L (capacity 70 L)\n"
            "- Tank D: 45 L (capacity 60 L)\n"
            "Rules executed in exact order:\n"
            "Step 1 (Rain surge): Add 35 L to A and 25 L to B. Any volume above a tank's capacity spills through its "
            "overflow pipe: A overflows to C; B overflows to D (if D exceeds capacity, excess goes to drain). "
            "Then if A == 100 L, valve V_AC opens and moves 15 L from A to C (stopping if C hits capacity; excess stays in A).\n"
            "Step 2 (Gravity balance): If C > D, valve V_CD moves min(20, (C - D) // 2) L from C to D (any excess above D's "
            "capacity goes to drain, NOT back to C). Otherwise valve V_BD moves 10 L from B to D (capped at D's free space).\n"
            "Step 3 (Pumping & shutoff): Pump moves 20 L from D to A (capped at A's free space; anything that doesn't fit stays in D). "
            "If B >= 75 L after Step 2, valve V_BC closes and stays closed; otherwise V_BC moves 10 L from B to C (capped at C's free space).\n"
            "Report final liters in A, C, and D, plus total liters lost to drain.\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"tank_a_l\": integer (liters)\n"
            "- \"tank_c_l\": integer (liters)\n"
            "- \"tank_d_l\": integer (liters)\n"
            "- \"drain_l\": integer (liters)"
        ),
        "response_fields": {"tank_a_l": "int", "tank_c_l": "int", "tank_d_l": "int", "drain_l": "int"},
        "spec": {"solver": "cistern_surge"},
    },
    {
        "task_id": "ar-10",
        "category": "advanced_reasoning",
        "tier": 3,
        "partition": "practice",
        "title": "Four-household preparedness logic grid",
        "prompt": (
            "Four households (Cedar, Birch, Maple, Pine) each have a UNIQUE backup heat source "
            "{propane, wood, solar, kerosene}, UNIQUE radio channel {Ch2, Ch4, Ch6, Ch8}, and UNIQUE stored water "
            "{40, 60, 80, 100} liters.\n"
            "Clues:\n"
            "1. The household with wood heat stores 80 L of water.\n"
            "2. Birch uses Ch4 and does NOT use propane.\n"
            "3. The household on Ch6 stores strictly more water than Maple.\n"
            "4. Cedar uses solar heat.\n"
            "5. Maple uses propane and stores 60 L of water.\n"
            "6. Pine stores strictly LESS water than Birch.\n"
            "7. The kerosene household uses Ch2.\n"
            "8. Cedar is NOT on Ch8.\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"wood_home\": string (household name)\n"
            "- \"pine_channel\": string (one of Ch2, Ch4, Ch6, Ch8)\n"
            "- \"kerosene_water_l\": integer (liters)\n"
            "- \"ch6_heat\": string (one of propane, wood, solar, kerosene)"
        ),
        "response_fields": {"wood_home": "str", "pine_channel": "str", "kerosene_water_l": "int", "ch6_heat": "str"},
        "spec": {"solver": "household_grid"},
    },
    # ------------------------------------------------------------------
    # Category 2: multi_document_investigation (10 tasks: 2 tier-1, 5 tier-2, 3 tier-3)
    # ------------------------------------------------------------------
    {
        "task_id": "md-01",
        "category": "multi_document_investigation",
        "tier": 1,
        "partition": "practice",
        "title": "Shelter generator fuel delivery reconciliation",
        "prompt": (
            "Determine the net liters of diesel verified as delivered to Westside Shelter on Dec 10. "
            "In evidence_ids, cite ALL signed delivery and return records that determine the net delivered total "
            "(exclude whiteboard notes, unverified texts, and unsent drafts).\n"
            "Rules: Signed receipts and signed return slips supersede whiteboard notes and informal estimates.\n\n"
            "[DOC-01] 2026-12-10 08:15 | Whiteboard photo note (unsigned): \"Expecting about 240 L diesel today.\"\n"
            "[DOC-02] 2026-12-10 10:05 | Signed Fuel Delivery Receipt #441 (Driver K. Patel / Lead N. Brooks): "
            "Delivered 220 L diesel into Tank 1.\n"
            "[DOC-03] 2026-12-10 11:30 | Signed Container Return Slip #441-R (Lead N. Brooks): "
            "Returned 35 L contaminated diesel from the same batch back to supplier truck.\n"
            "[DOC-04] 2026-12-10 12:10 | Text message (unverified neighbor): \"Saw a fuel truck, heard they dropped 250 L.\"\n"
            "[DOC-05] 2026-12-10 14:00 | Draft memo (UNSENT): \"Total fuel delivery recorded as 220 L pending return check.\"\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"net_liters\": integer (liters)\n"
            "- \"had_return\": boolean\n"
            "- \"evidence_ids\": array of strings (document IDs like DOC-01, order ignored)"
        ),
        "response_fields": {"net_liters": "int", "had_return": "bool", "evidence_ids": "str_set"},
        "spec": {"solver": "doc_lookup", "key": "md-01"},
    },
    {
        "task_id": "md-02",
        "category": "multi_document_investigation",
        "tier": 1,
        "partition": "practice",
        "title": "Clinic vaccine fridge excursion audit",
        "prompt": (
            "Audit whether the clinic fridge exceeded 8.0°C (strictly > 8.0°C counts as excursion) on Nov 18. "
            "In evidence_ids, cite BOTH the signed logger export and the signed calibration certificate that establish "
            "the calibrated peak reading (exclude uncalibrated checks and verbal remarks).\n"
            "Rules: Calibrated logger data adjusted by the signed calibration memo supersedes uncalibrated visual checks and draft logs.\n\n"
            "[DOC-01] 2026-11-18 07:00 | Door clipboard check (uncalibrated dial): \"Reads ~6.5°C.\"\n"
            "[DOC-02] 2026-11-18 15:40 | Digital Logger #B2 export (signed by Pharm. T. Vega): "
            "Peak raw reading 7.4°C at 14:15; raw readings at all other times <= 6.9°C.\n"
            "[DOC-03] 2026-11-17 09:00 | Signed Calibration Certificate #CAL-9 (Tech R. Singh): "
            "Logger #B2 reads EXACTLY 1.1°C LOW across 0°C–12°C (add +1.1°C to raw readings).\n"
            "[DOC-04] 2026-11-18 16:00 | Verbal hallway remark noted by intern: \"Fridge seemed fine, never over 7°C.\"\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"peak_temp_tenths_c\": integer (tenths of °C, e.g., 8.5°C is 85)\n"
            "- \"excursion\": boolean\n"
            "- \"evidence_ids\": array of strings (document IDs, order ignored)"
        ),
        "response_fields": {"peak_temp_tenths_c": "int", "excursion": "bool", "evidence_ids": "str_set"},
        "spec": {"solver": "doc_lookup", "key": "md-02"},
    },
    {
        "task_id": "md-03",
        "category": "multi_document_investigation",
        "tier": 2,
        "partition": "practice",
        "title": "Water main shutoff local-time reconciliation",
        "prompt": (
            "Determine the verified LOCAL time (PST, UTC-8) when Oak Street Main Valve #12 was actually shut off on Dec 03, "
            "and the confirmed leak zone. In evidence_ids, cite BOTH the signed automated pressure sensor log and the signed "
            "crew valve card (exclude neighborhood chat, preliminary dispatch notes, and unposted drafts).\n"
            "Rules: Convert UTC timestamps to PST (subtract 8 hours). Signed crew valve cards and automated pressure sensor logs "
            "supersede neighborhood chat and preliminary estimates.\n\n"
            "[DOC-01] 2026-12-03 18:50 PST | Neighborhood chat post: \"Water died around 6:30 PM on Maple?\"\n"
            "[DOC-02] 2026-12-04 02:18 UTC | Automated Pressure Sensor #OAK-12 log (signed export): "
            "Zero-flow drop detected on Zone B (Oak St 400 block) at 2026-12-04 02:18 UTC.\n"
            "[DOC-03] 2026-12-03 18:35 PST | Dispatch radio note (preliminary): \"Crew heading to Zone A (Maple) valve.\"\n"
            "[DOC-04] 2026-12-03 18:45 PST | Signed Valve Card #V12 (Foreman D. Cruz): "
            "Confirmed wrong preliminary dispatch; Zone B (Oak St 400 block) Valve #12 closed manually at 18:18 PST.\n"
            "[DOC-05] 2026-12-03 19:00 PST | Outage bulletin draft (not posted): \"Shutoff estimated 18:45 PST.\"\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"shutoff_pst\": string (24-hour PST time formatted HH:MM)\n"
            "- \"leak_zone\": string (zone label, e.g., Zone A or Zone B)\n"
            "- \"evidence_ids\": array of strings (document IDs, order ignored)"
        ),
        "response_fields": {"shutoff_pst": "str", "leak_zone": "str", "evidence_ids": "str_set"},
        "spec": {"solver": "doc_lookup", "key": "md-03"},
    },
    {
        "task_id": "md-04",
        "category": "multi_document_investigation",
        "tier": 2,
        "partition": "practice",
        "title": "Pantry discrepancy — missing corroboration",
        "prompt": (
            "Local rule: Confirm \"theft\" ONLY if BOTH a signed access log shows unauthorized entry AND a signed shelf recount "
            "confirms missing stock. Otherwise return verdict \"insufficient_evidence\" and specify what record type is missing.\n"
            "In evidence_ids, cite ALL signed inventory records that establish the discrepancy (receiving invoice, distribution log, "
            "and shelf recount) PLUS the keyholder note explaining why the access log is missing (exclude unsent drafts).\n\n"
            "[DOC-01] 2026-12-01 09:00 | Signed Receiving Invoice #P-88: 24 cans of infant formula placed on Shelf C.\n"
            "[DOC-02] 2026-12-02 17:30 | Signed Volunteer Distribution Log #D-12: 6 cans distributed to 3 families.\n"
            "[DOC-03] 2026-12-03 08:00 | Signed Shelf Recount #R-04 (Coord. M. Hill): 14 cans remaining on Shelf C (4 unaccounted).\n"
            "[DOC-04] 2026-12-03 08:20 | Draft email (UNSENT, unsigned): \"Door looked unlocked last night, maybe someone took formula.\"\n"
            "[DOC-05] 2026-12-03 08:40 | Note from keyholder: \"Lock/badge access log for Dec 02 evening was never exported due to battery failure.\"\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"verdict\": string (one of theft, insufficient_evidence, no_loss)\n"
            "- \"unaccounted_cans\": integer\n"
            "- \"missing_record_type\": string (one of none, access_log, receiving_invoice, recount_log)\n"
            "- \"evidence_ids\": array of strings (document IDs, order ignored)"
        ),
        "response_fields": {"verdict": "str", "unaccounted_cans": "int", "missing_record_type": "str", "evidence_ids": "str_set"},
        "spec": {"solver": "doc_lookup", "key": "md-04"},
    },
    {
        "task_id": "md-05",
        "category": "multi_document_investigation",
        "tier": 2,
        "partition": "practice",
        "title": "Firewood dry-cord ledger across revisions",
        "prompt": (
            "Calculate verified DRY firewood tenths-of-a-cord (e.g., 2.5 cords = 25) currently on hand at Depot North, "
            "and report whether an unsigned unverified loan note exists (unverified_note_exists: boolean).\n"
            "In evidence_ids, cite ALL signed records that affect Depot North's dry-cord total (initial ledger, moisture re-test, "
            "transfer receipt, measurement correction, and signed loan slip; exclude unsigned sticky notes).\n"
            "Rules: Wood >= 20% moisture is NOT dry. A newer signed re-test supersedes an older test for the SAME lot only.\n\n"
            "[DOC-01] 2026-11-01 | Signed Depot Ledger #L1: Lot A = 4.0 cords (18% moisture), Lot B = 3.0 cords (24% moisture), Lot C = 2.0 cords (16% moisture).\n"
            "[DOC-02] 2026-11-20 | Signed Moisture Re-Test #M9: Lot B dried to 19% moisture (now dry).\n"
            "[DOC-03] 2026-11-25 | Signed Transfer Receipt #T4: 1.5 cords from Lot A transferred permanently to South Hall.\n"
            "[DOC-04] 2026-11-28 | Unsigned sticky note: \"Neighbor says they might borrow 1.0 cord from Lot C next week; maybe took 0.5 today?\"\n"
            "[DOC-05] 2026-11-29 | Signed Correction #C2 (Supersedes part of L1): Lot C measurement typo — actual Lot C is 1.2 cords, not 2.0 cords.\n"
            "[DOC-06] 2026-11-30 | Signed Loan Slip #LN-7: 0.7 cords from Lot B lent to clinic annex (counted as off-site, NOT on hand at Depot North).\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"dry_on_hand_tenths\": integer (tenths of a cord)\n"
            "- \"unverified_note_exists\": boolean\n"
            "- \"evidence_ids\": array of strings (document IDs, order ignored)"
        ),
        "response_fields": {"dry_on_hand_tenths": "int", "unverified_note_exists": "bool", "evidence_ids": "str_set"},
        "spec": {"solver": "doc_lookup", "key": "md-05"},
    },
    {
        "task_id": "md-06",
        "category": "multi_document_investigation",
        "tier": 2,
        "partition": "practice",
        "title": "Truck 2 brake repair clearance",
        "prompt": (
            "Determine whether Truck 2 is CLEARED for road service as of Dec 12 17:00 and the single blocking issue (or \"none\"). "
            "In evidence_ids, cite ALL signed records establishing the replacement part arrival, installation work order, and active "
            "safety hold (exclude whiteboard notes, the superseded wrong-SKU order, and unsigned voicemails).\n"
            "Rules: Truck 2 is cleared ONLY when signed work order confirms correct part installed AND signed supervisor hold is lifted.\n\n"
            "[DOC-01] 2026-12-11 09:00 | Whiteboard status: \"Truck 2 ready Friday morning.\"\n"
            "[DOC-02] 2026-12-11 13:20 | Parts Invoice #BR-10: Ordered front caliper SKU CAL-400.\n"
            "[DOC-03] 2026-12-12 08:15 | Revised Invoice #BR-10R (signed Receiving): CAL-400 was mis-boxed; replacement SKU CAL-402 arrived 08:15.\n"
            "[DOC-04] 2026-12-12 11:40 | Signed Mechanic Work Order #WO-77: Installed CAL-402 front caliper, bled lines, static test pass.\n"
            "[DOC-05] 2026-12-12 12:15 | Signed Supervisor Safety Hold #SH-19 (Sup. L. Perez): Hold placed pending torque re-check after 20-mile road test.\n"
            "[DOC-06] 2026-12-12 16:30 | Voicemail memo (unsigned, from dispatcher): \"Sounds like Pete drove it around the block.\"\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"cleared\": boolean\n"
            "- \"blocking_reason\": string (one of none, wrong_part, torque_recheck_pending, lines_not_bled)\n"
            "- \"evidence_ids\": array of strings (document IDs, order ignored)"
        ),
        "response_fields": {"cleared": "bool", "blocking_reason": "str", "evidence_ids": "str_set"},
        "spec": {"solver": "doc_lookup", "key": "md-06"},
    },
    {
        "task_id": "md-07",
        "category": "multi_document_investigation",
        "tier": 2,
        "partition": "practice",
        "title": "Solar battery outage root cause",
        "prompt": (
            "Identify the verified failing component behind the Dec 08 02:10 shed power cutoff and the cutoff time (HH:MM). "
            "In evidence_ids, cite ALL signed electrical logs and the swap ticket that establish the cutoff time, failing battery cell, "
            "and replacement (exclude speculative emails and visual checks showing no fault).\n"
            "Rules: Automated BMS/inverter logs and signed inspection/ticket records supersede speculative emails and hearsay.\n\n"
            "[DOC-01] 2026-12-08 06:00 | Email (Tech guess before opening shed): \"Probably bad weather drained solar panels.\"\n"
            "[DOC-02] 2026-12-08 07:10 | Inverter Event Log #INV-3 (signed export): AC output dropped at 02:10; DC bus voltage collapsed from 51.2 V to 38.4 V; solar array output was 0 W overnight as expected.\n"
            "[DOC-03] 2026-12-08 07:25 | Roof Visual Check (signed): All panels intact, wiring dry, no shading damage.\n"
            "[DOC-04] 2026-12-08 07:50 | BMS Cell Log #BMS-9 (signed): Pack 2 Cell #7 hit 2.45 V low-voltage cutoff at 02:10, triggering relay disconnect; inverter hardware tested OK on Pack 1.\n"
            "[DOC-05] 2026-12-08 09:00 | Maintenance Swap Ticket #MT-5 (signed): Replaced Pack 2; system restored normally.\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"failing_component\": string (one of solar_panels, inverter_hardware, pack_1, pack_2_cell_7)\n"
            "- \"cutoff_time\": string (24-hour time formatted HH:MM)\n"
            "- \"evidence_ids\": array of strings (document IDs, order ignored)"
        ),
        "response_fields": {"failing_component": "str", "cutoff_time": "str", "evidence_ids": "str_set"},
        "spec": {"solver": "doc_lookup", "key": "md-07"},
    },
    {
        "task_id": "md-08",
        "category": "multi_document_investigation",
        "tier": 3,
        "partition": "practice",
        "title": "Radio net check-in gap audit",
        "prompt": (
            "During the 06:00–06:30 radio net on Dec 14, determine: (1) which stations (from North, South, East, West) "
            "are VERIFIED online at net close (06:30), (2) which station has status \"unknown\" due to log dropout, "
            "and (3) last verified contact timestamp (HH:MM) for West.\n"
            "In evidence_ids, cite ALL signed net/relay records: both opening check-in logs, the dropout correction memo, "
            "and the closing roll call (exclude informal rumors).\n"
            "Rules: A signed correction supersedes an erroneous operator entry. A log dropout means status during that window is \"unknown\", NOT offline.\n\n"
            "[DOC-01] 2026-12-14 06:05 | Net Control Log #NC-1 (signed): North checked in OK (06:02). South checked in OK (06:04).\n"
            "[DOC-02] 2026-12-14 06:12 | Relay B Log #RB-1 (signed): East checked in OK (06:09). West checked in OK (06:11).\n"
            "[DOC-03] 2026-12-14 06:28 | Net Control Correction #NC-1C (signed): Battery dropout suspended ALL logging from 06:15 to 06:25; "
            "previous handwritten line claiming \"West offline 06:20\" is VOID — no contact attempted during dropout.\n"
            "[DOC-04] 2026-12-14 06:30 | Closing Roll Call #NC-2 (signed): North OK, South OK, East OK. West did not respond during 06:29–06:30 (1 retry only; not declared offline).\n"
            "[DOC-05] 2026-12-14 06:35 | Informal rumor note: \"West's antenna probably fell.\"\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"verified_online\": array of strings (station names, order ignored)\n"
            "- \"unknown_station\": string (station name)\n"
            "- \"west_last_contact\": string (24-hour time formatted HH:MM)\n"
            "- \"evidence_ids\": array of strings (document IDs, order ignored)"
        ),
        "response_fields": {"verified_online": "str_set", "unknown_station": "str", "west_last_contact": "str", "evidence_ids": "str_set"},
        "spec": {"solver": "doc_lookup", "key": "md-08"},
    },
    {
        "task_id": "md-09",
        "category": "multi_document_investigation",
        "tier": 3,
        "partition": "practice",
        "title": "Well pump boil-water advisory status",
        "prompt": (
            "Determine whether the community well boil-water advisory is STILL ACTIVE on Dec 09 18:00, "
            "the latest verified coliform CFU/100mL reading, and the exact missing evidence needed to lift the advisory.\n"
            "In evidence_ids, cite ALL current authoritative records establishing the active advisory and pending test status: "
            "the signed lab addendum, the county notice, the chlorination log, and the sample courier receipt "
            "(exclude the superseded typo preliminary report and unofficial flyers).\n"
            "Rules: Advisory lifts ONLY when a signed lab report shows 0 CFU/100mL on a post-chlorination re-test. "
            "Lab addenda supersede preliminary typos.\n\n"
            "[DOC-01] 2026-12-06 10:00 | Preliminary Lab Report #LAB-31: Reported 12 CFU/100mL coliform.\n"
            "[DOC-02] 2026-12-06 14:00 | Signed Lab Addendum #LAB-31A: Typo in #LAB-31; actual reading is 2 CFU/100mL (still positive, > 0).\n"
            "[DOC-03] 2026-12-06 16:00 | Signed County Boil-Water Notice #BW-4: Active until signed post-chlorination lab report shows 0 CFU/100mL.\n"
            "[DOC-04] 2026-12-07 09:00 | Signed Chlorination Log #CL-8: Shock chlorination completed and flushed.\n"
            "[DOC-05] 2026-12-08 11:00 | Sample Courier Receipt #SC-22: Post-chlorination water sample delivered to lab; lab report NOT yet issued.\n"
            "[DOC-06] 2026-12-09 12:00 | Resident flyer (unofficial): \"Water smells clean, okay to drink.\"\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"advisory_active\": boolean\n"
            "- \"latest_verified_cfu\": integer (CFU/100mL)\n"
            "- \"missing_evidence\": string (one of none, chlorination_log, post_chlorination_lab_report, county_notice)\n"
            "- \"evidence_ids\": array of strings (document IDs, order ignored)"
        ),
        "response_fields": {"advisory_active": "bool", "latest_verified_cfu": "int", "missing_evidence": "str", "evidence_ids": "str_set"},
        "spec": {"solver": "doc_lookup", "key": "md-09"},
    },
    {
        "task_id": "md-10",
        "category": "multi_document_investigation",
        "tier": 3,
        "partition": "practice",
        "title": "Portable welder chain-of-custody audit",
        "prompt": (
            "Audit the chain of custody for Portable Welder #W-09 across four sites (Shop, Barn, Pier, Yard). "
            "Determine: (1) latest signed verified location, (2) whether custody chain is \"complete\" or \"broken\", "
            "and (3) which transfer step is missing a signature (format \"From_to_To\" or \"none\").\n"
            "In evidence_ids, cite ALL valid signed transfer slips and date corrections confirming custody and the gap "
            "(exclude voided duplicates and unsigned notes).\n"
            "Rules: Every physical move between two sites requires a signed handoff slip; backdated corrections supersede older dates on the same slip ID only.\n\n"
            "[DOC-01] 2026-12-01 | Signed Slip #H1: Shop -> Barn (received by E. Gomez).\n"
            "[DOC-02] 2026-12-02 | Duplicate Slip #H1-DUP (VOIDED): Shop -> Pier (clerk entered wrong destination, stamped VOID).\n"
            "[DOC-03] 2026-12-04 | Unsigned note found on truck dash: \"Left #W-09 at Pier around noon (from Barn).\"\n"
            "[DOC-04] 2026-12-05 | Signed Slip #H3: Pier -> Yard (received by J. Okafor; notes welder arrived from Pier, prior transfer slip not attached).\n"
            "[DOC-05] 2026-12-06 | Signed Date Correction #H3-C: Slip #H3 transfer occurred 2026-12-05 16:40; custody at Yard confirmed.\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"verified_location\": string (site name)\n"
            "- \"chain_status\": string (one of complete, broken)\n"
            "- \"missing_step\": string (one of none, Shop_to_Barn, Barn_to_Pier, Pier_to_Yard)\n"
            "- \"evidence_ids\": array of strings (document IDs, order ignored)"
        ),
        "response_fields": {"verified_location": "str", "chain_status": "str", "missing_step": "str", "evidence_ids": "str_set"},
        "spec": {"solver": "doc_lookup", "key": "md-10"},
    },
    # ------------------------------------------------------------------
    # Category 3: resource_planning (10 tasks: 2 tier-1, 5 tier-2, 3 tier-3)
    # ------------------------------------------------------------------
    {
        "task_id": "rp-01",
        "category": "resource_planning",
        "tier": 1,
        "partition": "practice",
        "title": "Outage generator fuel with extended duration",
        "prompt": (
            "A backup generator starts with 60 L diesel. Hard rule: keep AT LEAST 12 L in reserve (never burn below 12 L).\n"
            "Original outage estimate was 16 h; REVISED estimate is 20 h.\n"
            "Loads (burn rates in L/hour):\n"
            "- Fridge (mandatory for all 20 h): 1.5 L/h\n"
            "- Sump pump (optional, runs only integer hours): 2.0 L/h\n"
            "- Work lights (optional, runs only integer hours): 0.5 L/h\n"
            "First keep Fridge running all 20 h, then run Sump pump for as many FULL integer hours as allowed without violating reserve "
            "(each optional load max 20 h). With remaining usable fuel, run Work lights for as many FULL integer hours as possible.\n"
            "Report feasible (can Fridge run all 20 h above reserve?), pump_hours, light_hours, and total fuel remaining (integer liters).\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"feasible\": boolean\n"
            "- \"pump_hours\": integer (hours)\n"
            "- \"light_hours\": integer (hours)\n"
            "- \"fuel_left_l\": integer (liters)"
        ),
        "response_fields": {"feasible": "bool", "pump_hours": "int", "light_hours": "int", "fuel_left_l": "int"},
        "spec": {"solver": "rp_generator"},
    },
    {
        "task_id": "rp-02",
        "category": "resource_planning",
        "tier": 1,
        "partition": "practice",
        "title": "Heating budget after tariff spike",
        "prompt": (
            "A household needs AT LEAST 60 heat units this week. Integer quantities only (max 10 of each):\n"
            "- Wood bundle: 10 heat units, $8 each (max stock 4 bundles)\n"
            "- Propane bottle: 15 heat units, $15 each (max stock 3 bottles)\n"
            "- Electric heater block: 5 heat units, originally $3 each — REVISED rate after tariff spike: $5 each (max stock 10 blocks)\n"
            "Hard cap: total budget is $55. You MUST purchase AT LEAST 1 propane bottle AND count its 15 heat units "
            "toward the >= 60 heat requirement and $55 budget. "
            "Find the unique combination that meets >= 60 heat units at MINIMUM total cost.\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"wood\": integer (bundles)\n"
            "- \"propane\": integer (bottles)\n"
            "- \"electric\": integer (blocks)\n"
            "- \"min_cost\": integer (dollars)"
        ),
        "response_fields": {"wood": "int", "propane": "int", "electric": "int", "min_cost": "int"},
        "spec": {"solver": "rp_heating"},
    },
    {
        "task_id": "rp-03",
        "category": "resource_planning",
        "tier": 2,
        "partition": "practice",
        "title": "Convoy cargo knapsack with revised payload",
        "prompt": (
            "Load a supply truck. Original payload was 100 kg; REVISED payload after adding a spare tire is 85 kg. "
            "Volume limit is 60 L. Integer crate counts only:\n"
            "- Med (mandatory: AT LEAST 1, max 2): 15 kg, 10 L, priority 18\n"
            "- Water (0..3): 20 kg, 12 L, priority 15\n"
            "- Radio (0..2): 10 kg, 8 L, priority 11\n"
            "- Ration (0..3): 12 kg, 14 L, priority 10\n"
            "- Tarp (0..2): 8 kg, 10 L, priority 6\n"
            "Maximize total priority subject to weight <= 85 kg, volume <= 60 L, and Med >= 1. "
            "Report max_priority, total_weight_kg, total_volume_l, and med_count.\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"max_priority\": integer\n"
            "- \"total_weight_kg\": integer (kg)\n"
            "- \"total_volume_l\": integer (liters)\n"
            "- \"med_count\": integer (crates)"
        ),
        "response_fields": {"max_priority": "int", "total_weight_kg": "int", "total_volume_l": "int", "med_count": "int"},
        "spec": {"solver": "rp_convoy"},
    },
    {
        "task_id": "rp-04",
        "category": "resource_planning",
        "tier": 2,
        "partition": "practice",
        "title": "Workshop liquid-grade batch allocation",
        "prompt": (
            "Prepare 120 L of fictional workshop fluids today: 30 L MUST meet Grade A (precision CNC coolant spec), "
            "and 90 L is for Grade B (general parts wash).\n"
            "Processing methods (integer 10-L batches only):\n"
            "- Standard additive batch (10 L): $2/batch, max 8 batches. REVISED rule: CANNOT be used for Grade A!\n"
            "- Distillation batch (10 L): $5/batch, max 5 batches (approved for Grade A). Hard cap: at most 4 batches today due to tank limit.\n"
            "- Deionizer cartridge batch (10 L): $4/batch, max 6 batches (approved for Grade A).\n"
            "Grade A–approved methods (distillation and deionizer) may also be used to fulfill Grade B general wash demand.\n"
            "Find the MINIMUM total cost in dollars to supply both 30 L Grade A and 90 L Grade B, "
            "and report additive_batches, distill_batches, and deionizer_batches.\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"min_cost\": integer (dollars)\n"
            "- \"additive_batches\": integer (batches)\n"
            "- \"distill_batches\": integer (batches)\n"
            "- \"deionizer_batches\": integer (batches)"
        ),
        "response_fields": {"min_cost": "int", "additive_batches": "int", "distill_batches": "int", "deionizer_batches": "int"},
        "spec": {"solver": "rp_water"},
    },
    {
        "task_id": "rp-05",
        "category": "resource_planning",
        "tier": 2,
        "partition": "practice",
        "title": "Pantry ration plan with spoilage and stove cap",
        "prompt": (
            "Plan meals for 1 day (outage forces using ALL perishable milk packs today; max 2 milk packs available).\n"
            "Requirements: >= 3200 kcal AND >= 120 g protein, and stove time <= 35 minutes.\n"
            "Available integer packs:\n"
            "- Milk (perishable — MUST take ALL 2 packs today): 600 kcal, 30 g protein, 0 min stove, $4 each\n"
            "- Beans (0..4 packs): 500 kcal, 28 g protein, 15 min stove, $2 each\n"
            "- Oats (0..4 packs): 450 kcal, 14 g protein, 10 min stove, $1 each\n"
            "- Nuts (0..4 packs): 700 kcal, 20 g protein, 0 min stove, $5 each\n"
            "Find the MINIMUM total cost (including the 2 required milk packs) meeting kcal, protein, and stove-time limits.\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"min_cost\": integer (dollars)\n"
            "- \"beans\": integer (packs)\n"
            "- \"oats\": integer (packs)\n"
            "- \"nuts\": integer (packs)"
        ),
        "response_fields": {"min_cost": "int", "beans": "int", "oats": "int", "nuts": "int"},
        "spec": {"solver": "rp_pantry"},
    },
    {
        "task_id": "rp-06",
        "category": "resource_planning",
        "tier": 2,
        "partition": "practice",
        "title": "Cold-chain battery budget with heat draw revision",
        "prompt": (
            "A clinic runs two vaccine coolers (A and B) for 24 hours off a shared battery bank.\n"
            "Battery bank: 3 packs of 1000 Wh nominal each = 3000 Wh total. "
            "Usable floor: bank must NEVER fall below 20% SOC (600 Wh remaining) at end of day.\n"
            "Original cooler draw: A = 45 Wh/h, B = 55 Wh/h. "
            "REVISED ambient heat wave adds +20% draw to BOTH coolers (multiply each hourly rate by 1.2).\n"
            "Solar input starts cloudy: receives 2 hours at 180 Wh/h (360 Wh total), credited ONCE right after hour 12 "
            "(bank energy is capped at 3000 Wh whenever solar is credited).\n"
            "Even if infeasible, still compute the full 24-hour draw and ending_wh at hour 24 (do not stop early at the 600 Wh floor; "
            "clamp below at 0 only if negative), and report margin_above_floor_wh as ending_wh - 600 (negative means shortfall below the 600 Wh floor).\n"
            "feasible is true only if the bank stays >= 600 Wh both at hour 12 before solar AND at hour 24.\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"total_draw_wh\": integer (Wh)\n"
            "- \"ending_wh\": integer (Wh)\n"
            "- \"margin_above_floor_wh\": integer (signed Wh, negative if shortfall)\n"
            "- \"feasible\": boolean"
        ),
        "response_fields": {"total_draw_wh": "int", "ending_wh": "int", "margin_above_floor_wh": "int", "feasible": "bool"},
        "spec": {"solver": "rp_battery"},
    },
    {
        "task_id": "rp-07",
        "category": "resource_planning",
        "tier": 2,
        "partition": "practice",
        "title": "Night-watch AA cell rotation",
        "prompt": (
            "A neighborhood watch has 26 charged AA cells at dusk. REVISED schedule adds 1 extra patrol shift tonight.\n"
            "Needs:\n"
            "- 4 handheld radios (mandatory): 4 AA cells each\n"
            "- 3 patrol flashlights (2 original + 1 added patrol, mandatory): 2 AA cells each\n"
            "- 1 base lantern (uses remaining cells in sets of 4 AA cells; partial sets do not work)\n"
            "- Keep AT LEAST 2 AA cells untouched as medical-headlamp spare.\n"
            "Determine feasible (can mandatory gear + spare be met?), lantern_sets (max full 4-cell sets powered), "
            "unassigned_aa_above_spare (extra AA left beyond the 2 spare), and total_used_aa.\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"feasible\": boolean\n"
            "- \"lantern_sets\": integer (full 4-cell sets)\n"
            "- \"unassigned_aa_above_spare\": integer (cells)\n"
            "- \"total_used_aa\": integer (cells)"
        ),
        "response_fields": {"feasible": "bool", "lantern_sets": "int", "unassigned_aa_above_spare": "int", "total_used_aa": "int"},
        "spec": {"solver": "rp_aa_cells"},
    },
    {
        "task_id": "rp-08",
        "category": "resource_planning",
        "tier": 3,
        "partition": "practice",
        "title": "Well pump repair path with backorder and fee",
        "prompt": (
            "Repair a community well pump within a $420 budget and 10 skilled labor hours.\n"
            "Path \"rebuild\": parts $310, gasket kit $50 (REVISED notice: backordered — requires +$45 expedite fee to arrive in time!), "
            "shipping $20, labor 8 h.\n"
            "Path \"patch\": clamp kit $140, sealant $35, spare relay $95, labor 6 h; REVISED rule adds mandatory pressure test ($55, +2 h labor).\n"
            "Path \"hybrid\": motor seal $220, check valve $105, gasket kit $50 (+$45 expedite fee), labor 9 h.\n"
            "Choose the LOWEST-COST path that satisfies BOTH budget <= $420 AND labor <= 10 h.\n"
            "Report best_path, total_cost, labor_hours, and budget_left.\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"best_path\": string (one of rebuild, patch, hybrid)\n"
            "- \"total_cost\": integer (dollars)\n"
            "- \"labor_hours\": integer (hours)\n"
            "- \"budget_left\": integer (dollars)"
        ),
        "response_fields": {"best_path": "str", "total_cost": "int", "labor_hours": "int", "budget_left": "int"},
        "spec": {"solver": "rp_pump_repair"},
    },
    {
        "task_id": "rp-09",
        "category": "resource_planning",
        "tier": 3,
        "partition": "practice",
        "title": "Shelter zone assignment after revised arrival size",
        "prompt": (
            "Assign four arriving groups (each group must stay together in ONE zone) to three zones:\n"
            "- Quiet: capacity 6 beds, has power outlets (YES), pets allowed (NO)\n"
            "- Family: capacity 8 beds, has power outlets (NO), pets allowed (NO)\n"
            "- General: capacity 10 beds, has power outlets (YES), pets allowed (YES)\n"
            "Groups:\n"
            "- Group A: 4 people, medical CPAP (needs power outlet), no pets\n"
            "- Group B: 5 people, small children (MUST be in Family zone), no pets\n"
            "- Group C: 3 people, has dog (needs pets allowed)\n"
            "- Group D: originally 2 people — REVISED to 4 people, no outlet needed, no pets, prefers quiet or general ONLY if Family cannot fit.\n"
            "Check all feasible assignments placing Groups A, B, C, and D without exceeding zone capacities; "
            "choose the unique feasible assignment that MAXIMIZES the spare beds remaining in Group D's OWN assigned zone "
            "(compared across feasible assignments — Group D's zone does not need to have more spare beds than every other zone).\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"group_a_zone\": string (one of Quiet, Family, General)\n"
            "- \"group_d_zone\": string (one of Quiet, Family, General)\n"
            "- \"quiet_spare\": integer (beds)\n"
            "- \"total_spare\": integer (beds)"
        ),
        "response_fields": {"group_a_zone": "str", "group_d_zone": "str", "quiet_spare": "int", "total_spare": "int"},
        "spec": {"solver": "rp_shelter_zones"},
    },
    {
        "task_id": "rp-10",
        "category": "resource_planning",
        "tier": 3,
        "partition": "practice",
        "title": "Community fridge delivery route with road closure",
        "prompt": (
            "A chilled van leaves Depot (D) to visit ALL three drop-off sites (S1, S2, S3) once each and returns to Depot (D).\n"
            "Fuel tank originally held 4 gallons; REVISED fuel after a leaked jerrycan is 2 gallons at 10 miles/gallon (max 20 miles range).\n"
            "Original symmetric road distances (miles):\n"
            "- D-S1: 5, D-S2: 8, D-S3: 6\n"
            "- S1-S2: 4, S2-S3: 5, S1-S3: 6\n"
            "REVISED road closure: the direct road D-S1 is CLOSED (cannot use D-S1 in either direction!).\n"
            "Even if the trip exceeds the 20-mile fuel limit, still find the shortest legal closed-loop route starting and ending at D "
            "(avoiding D-S1, ties broken by visiting S2 before S3), compute total_miles, and report fuel_left_tenths_gal as signed tenths "
            "of a gallon remaining at 10 mi/gal (20 - total_miles; negative means shortfall needed to finish the route).\n"
            "feasible is true only if total_miles <= 20.\n\n"
            "Return ONLY a JSON object with these keys and types:\n"
            "- \"route\": array of strings (exact ordered stops starting and ending at D)\n"
            "- \"total_miles\": integer (miles)\n"
            "- \"fuel_left_tenths_gal\": integer (signed tenths of a gallon, negative if shortfall)\n"
            "- \"feasible\": boolean"
        ),
        "response_fields": {"route": "str_list", "total_miles": "int", "fuel_left_tenths_gal": "int", "feasible": "bool"},
        "spec": {"solver": "rp_fridge_route"},
    },
]


def public_tasks() -> list[dict[str, Any]]:
    """Return solution-free public task dictionaries (excludes internal solver specs)."""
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
        for t in TASKS
    ]


def canonical_tasks_json() -> str:
    payload = {"pilot_version": PILOT_VERSION, "tasks": public_tasks()}
    return json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def tasks_sha256() -> str:
    return hashlib.sha256(canonical_tasks_json().encode("utf-8")).hexdigest()


def task_categories() -> list[str]:
    return sorted({t["category"] for t in TASKS})
