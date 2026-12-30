(() => {
'use strict';
const byId = id => document.getElementById(id);
function add(parent, tag, text = '', cls = '') {
  const el = document.createElement(tag);
  el.textContent = text;
  if (cls) el.className = cls;
  parent.append(el);
  return el;
}

/* HARDER_PRACTICE_DATA_START */
const HARDER_PRACTICE_DATA = {"categories":[{"id":"advanced_reasoning","label":"Reasoning","short_label":"Reasoning"},{"id":"resource_planning","label":"Planning","short_label":"Planning"},{"id":"multi_document_investigation","label":"Documents","short_label":"Documents"}],"focus_areas":[{"action":"Check unit conversions, revised balances, percentage returns, and caps step by step.","id":"arithmetic_verification","label":"Arithmetic verification"},{"action":"Verify every clue, scope link, and single-JSON format before finalizing.","id":"constraints","label":"Constraints"},{"action":"List feasible options against every limit before selecting the minimum or maximum.","id":"optimization","label":"Optimization"}],"models":[{"by_category":{"advanced_reasoning":{"exact_passed":5,"fields_passed":32,"fields_total":46,"mean_partial_pct":65.0,"multi_json_blocks":0,"output_issues":1,"token_limits":1,"total_tasks":10},"multi_document_investigation":{"exact_passed":4,"fields_passed":23,"fields_total":37,"mean_partial_pct":60.0,"multi_json_blocks":0,"output_issues":0,"token_limits":0,"total_tasks":10},"resource_planning":{"exact_passed":1,"fields_passed":16,"fields_total":40,"mean_partial_pct":40.0,"multi_json_blocks":0,"output_issues":1,"token_limits":1,"total_tasks":10}},"id":"qwen3.8:27b","label":"Qwen3.8 27B","overall":{"exact_passed":10,"fields_passed":71,"fields_total":123,"mean_partial_pct":55.0,"multi_json_blocks":0,"output_issues":2,"token_limits":2,"total_tasks":30},"short_label":"Qwen3.8"},{"by_category":{"advanced_reasoning":{"exact_passed":1,"fields_passed":18,"fields_total":46,"mean_partial_pct":39.8,"multi_json_blocks":1,"output_issues":1,"token_limits":0,"total_tasks":10},"multi_document_investigation":{"exact_passed":3,"fields_passed":20,"fields_total":37,"mean_partial_pct":53.3,"multi_json_blocks":2,"output_issues":2,"token_limits":0,"total_tasks":10},"resource_planning":{"exact_passed":6,"fields_passed":28,"fields_total":40,"mean_partial_pct":70.0,"multi_json_blocks":0,"output_issues":0,"token_limits":0,"total_tasks":10}},"id":"hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M","label":"Qwen4 35B-A3B","overall":{"exact_passed":10,"fields_passed":66,"fields_total":123,"mean_partial_pct":54.4,"multi_json_blocks":3,"output_issues":3,"token_limits":0,"total_tasks":30},"short_label":"Qwen4"}],"partition":"practice","settings":{"format_forced":false,"num_ctx":8192,"num_predict":2048,"seed":42,"temperature":0,"think":false,"tools_enabled":false},"settings_signature":"388b27052bb2ef9e","suite":"extension","tasks":[{"category":"advanced_reasoning","expected_sha256":{"slot_1":"f1c088308646b4baf07f8b074e57f77221310cd67a37dc2c3e2bcb14016b8245","slot_2":"0ed25654f190029e57ddb413b361cf93c1db4dd5b8ac10411b9706004b2ba02a","slot_3":"9011a593c455b5a2d9d5e4047ec070d11ced36ce058f008586b06262a6d44c21","slot_4":"bbce0ed84d4a9bb8a1c77b1badf70906999c0290b56e4e62dc953aca4a2843fb","slot_5":"b9c3776d0827f054e5e86e4074d3f44f22e653195e55f62551745657086dfd0e"},"focus_area":"constraints","outcome":"split","prompt":"Five print trays (Amber, Cobalt, Flint, Ochre, Slate) occupy distinct rack slots numbered 1 to 5 in a row.\nConstraints:\n1. Ochre sits in slot 2.\n2. Amber sits immediately to the right of Flint (slot[Amber] = slot[Flint] + 1).\n3. Slate sits strictly to the left of Cobalt.\n4. Exactly 2 slots sit between Slate and Amber (|slot[Slate] - slot[Amber]| = 3).\n\nReturn ONLY a JSON object with these keys and types (values are tray names):\n- \"slot_1\": string\n- \"slot_2\": string\n- \"slot_3\": string\n- \"slot_4\": string\n- \"slot_5\": string","response_fields":{"slot_1":"str","slot_2":"str","slot_3":"str","slot_4":"str","slot_5":"str"},"results":{"hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M":{"exact_pass":false,"failure_reason":"partial","fields_passed":2,"fields_total":5,"missed_fields":["slot_1","slot_3","slot_4"],"output_issue":null,"partial_pct":40.0},"qwen3.8:27b":{"exact_pass":true,"failure_reason":"ok","fields_passed":5,"fields_total":5,"missed_fields":[],"output_issue":null,"partial_pct":100.0}},"task_id":"ex-ar-01","tier":1,"title":"Print shop drying-rack lineup"},{"category":"advanced_reasoning","expected_sha256":{"c1":"cbe0b0618736b2cbebe43f4918d9b7c490ccc60c5f0544fbcf21ff69fa813e1e","c2":"155b24bd53bf6ca0332bb8a119e36769d5f4fa22d76fc652a6d2c18857dfb16c","c3":"c58cbc1e042c3c5c90b148a8dad8fcf21354ed75bf40bab2bd0e2514b155c02f"},"focus_area":"constraints","outcome":"shared_miss","prompt":"A pottery kiln lock uses 3 DISTINCT integer digits from {1, 2, 3, 4, 5} in positions c1, c2, c3.\nexact = right digit in right slot; misplaced = right digit in wrong slot:\n- Guess 123: exact 1, misplaced 1\n- Guess 245: exact 1, misplaced 1\n- Guess 351: exact 1, misplaced 1\n- Guess 524: exact 0, misplaced 2\nExtra constraint: c1 + c2 + c3 = 10 and c1 < c3.\n\nReturn ONLY a JSON object with these keys and types (each value is an integer 1..5):\n- \"c1\": integer\n- \"c2\": integer\n- \"c3\": integer","response_fields":{"c1":"int","c2":"int","c3":"int"},"results":{"hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M":{"exact_pass":false,"failure_reason":"wrong_answer","fields_passed":0,"fields_total":3,"missed_fields":["c1","c2","c3"],"output_issue":null,"partial_pct":0.0},"qwen3.8:27b":{"exact_pass":false,"failure_reason":"wrong_answer","fields_passed":0,"fields_total":3,"missed_fields":["c1","c2","c3"],"output_issue":null,"partial_pct":0.0}},"task_id":"ex-ar-02","tier":1,"title":"Pottery kiln 3-digit dial deduction"},{"category":"advanced_reasoning","expected_sha256":{"pos_1":"a8ee7d79790e9064fff719d9e7154a0a3c91d2b9d90ec4c874b9a4ec15120f04","pos_2":"a133b3f8a9e9fb2ed006e68cd26fc28bb2de661761cb937266f0c48ca9f26bc0","pos_3":"01663310b81bdb1aadaa54dfb8e897be4859435d7904e34f3f77a8a7f11b6f1d","pos_4":"8c4b6843a83d28d51b476183f168447891f3dc4c237f87bf20d5ab8aeebe806d"},"focus_area":"constraints","outcome":"both_solved","prompt":"Four binding jobs (Atlas, Folio, Ledger, Zine) run sequentially in positions 1, 2, 3, and 4.\nConstraints:\n1. Atlas runs before Ledger.\n2. Folio is NOT in position 1 and NOT in position 4.\n3. Zine runs immediately before Folio (pos[Zine] + 1 = pos[Folio]).\n4. Ledger does NOT run in position 3.\n5. Zine does NOT run in position 1.\n\nReturn ONLY a JSON object with these keys and types (values are job names):\n- \"pos_1\": string\n- \"pos_2\": string\n- \"pos_3\": string\n- \"pos_4\": string","response_fields":{"pos_1":"str","pos_2":"str","pos_3":"str","pos_4":"str"},"results":{"hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M":{"exact_pass":true,"failure_reason":"ok","fields_passed":4,"fields_total":4,"missed_fields":[],"output_issue":null,"partial_pct":100.0},"qwen3.8:27b":{"exact_pass":true,"failure_reason":"ok","fields_passed":4,"fields_total":4,"missed_fields":[],"output_issue":null,"partial_pct":100.0}},"task_id":"ex-ar-03","tier":1,"title":"Bookbinding press turn order"},{"category":"advanced_reasoning","expected_sha256":{"frame_1":"b8eabe1255ebe122e5a124c19ab480cf7e45670791afe142152d852bc4542bc4","frame_2":"33b07301655f11f7c463137eaed22ad0b5acd19d9f4560af11377fbfa33a9483","frame_3":"2b79f45a13360d601f42dcef8470e46d6ecf7f2f0551433b4e4c53598e0da287","frame_4":"8774af7da0fb9b4a8020051415ff57a2935a69905e3914272ff25ac1bcb3bb1d","frame_5":"622682c16e44786911731bed73c12ca39ce34dfb3d4b9a64a5334ca0e133630b","frame_6":"57ea31a865bb2d335446432ea5a90595879027e866d03922f5accf6a174d4b2f"},"focus_area":"constraints","outcome":"split","prompt":"Six crops (Beets, Chard, Kale, Leeks, Peas, Radish) occupy distinct frames numbered 1 to 6 left-to-right.\nConstraints:\n1. Peas is at one end (frame 1 or frame 6).\n2. Kale is immediately to the left of Chard (frame[Kale] + 1 = frame[Chard]).\n3. Beets sits in frame 4.\n4. Exactly 3 frames sit between Leeks and Peas (|frame[Leeks] - frame[Peas]| = 4).\n5. Radish sits strictly to the right of Beets.\n6. Kale is NOT in frame 1.\n7. Leeks sits strictly to the right of Chard.\n\nReturn ONLY a JSON object with these keys and types (values are crop names):\n- \"frame_1\": string\n- \"frame_2\": string\n- \"frame_3\": string\n- \"frame_4\": string\n- \"frame_5\": string\n- \"frame_6\": string","response_fields":{"frame_1":"str","frame_2":"str","frame_3":"str","frame_4":"str","frame_5":"str","frame_6":"str"},"results":{"hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M":{"exact_pass":false,"failure_reason":"partial","fields_passed":4,"fields_total":6,"missed_fields":["frame_1","frame_6"],"output_issue":null,"partial_pct":66.67},"qwen3.8:27b":{"exact_pass":true,"failure_reason":"ok","fields_passed":6,"fields_total":6,"missed_fields":[],"output_issue":null,"partial_pct":100.0}},"task_id":"ex-ar-04","tier":2,"title":"Community garden cold-frame row"},{"category":"advanced_reasoning","expected_sha256":{"p1":"684930757fcd01ce8bcd8446be597212be8d168a70b4b49bfe650d4f451c253e","p2":"67dce5b50624d06499ab9fe6c222993723f7e9c925b5d3d9ec5b9420e82e4019","p3":"53962e2f116832091d939b8400f22b92755162a2559f6b28163fc2372ac953c9","p4":"d236c0f2d1e013b238d62c81d1454635d67f7d25027d318860287bb41d436895"},"focus_area":"constraints","outcome":"shared_miss","prompt":"A 4-letter shelf tag uses 4 DISTINCT letters from {A, B, C, D, E, F, G} in positions p1, p2, p3, p4.\nexact = right letter in right position; misplaced = right letter in wrong position:\n- Guess ABCD: exact 0, misplaced 1\n- Guess CDEF: exact 1, misplaced 1\n- Guess EFGA: exact 1, misplaced 2\n- Guess BGAE: exact 1, misplaced 2\n- Guess FABC: exact 0, misplaced 2\nExtra constraint: p1 comes earlier alphabetically than p4, and p2 is a vowel (A or E).\n\nReturn ONLY a JSON object with these keys and types (single uppercase letters A..G):\n- \"p1\": string\n- \"p2\": string\n- \"p3\": string\n- \"p4\": string","response_fields":{"p1":"str","p2":"str","p3":"str","p4":"str"},"results":{"hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M":{"exact_pass":false,"failure_reason":"partial","fields_passed":3,"fields_total":4,"missed_fields":["p3"],"output_issue":null,"partial_pct":75.0},"qwen3.8:27b":{"exact_pass":false,"failure_reason":"partial","fields_passed":1,"fields_total":4,"missed_fields":["p1","p2","p3"],"output_issue":null,"partial_pct":25.0}},"task_id":"ex-ar-05","tier":2,"title":"Archive shelf 4-letter tag deduction"},{"category":"advanced_reasoning","expected_sha256":{"d1_am":"2ee71210be572471e27ccea86f38d567cc6a43cbcf6da5b92f7d7778e358d380","d1_pm":"64f5017533a2173fe15757b6f6d4d9db00b3939c3ec02caf72daab93762f584f","d2_am":"53e403753b504862787192a1cb29a56fb8bba32fae8666de91c7379c357227e1","d2_pm":"2ee71210be572471e27ccea86f38d567cc6a43cbcf6da5b92f7d7778e358d380","d3_am":"53e403753b504862787192a1cb29a56fb8bba32fae8666de91c7379c357227e1","d3_pm":"64f5017533a2173fe15757b6f6d4d9db00b3939c3ec02caf72daab93762f584f"},"focus_area":"constraints","outcome":"shared_miss","prompt":"Three volunteers (Nia, Owen, Priya) cover 6 dock shifts across 3 days: d1_am, d1_pm, d2_am, d2_pm, d3_am, d3_pm.\nConstraints:\n1. Each volunteer works EXACTLY 2 shifts total and never both shifts on the same day.\n2. Cooldown: whoever works d1_pm cannot work d2_am; whoever works d2_pm cannot work d3_am.\n3. Owen works d1_pm.\n4. Nia is unavailable on d2_am and d3_pm.\n5. Priya works d3_am.\n\nReturn ONLY a JSON object with these keys and types (values are volunteer names):\n- \"d1_am\": string\n- \"d1_pm\": string\n- \"d2_am\": string\n- \"d2_pm\": string\n- \"d3_am\": string\n- \"d3_pm\": string","response_fields":{"d1_am":"str","d1_pm":"str","d2_am":"str","d2_pm":"str","d3_am":"str","d3_pm":"str"},"results":{"hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M":{"exact_pass":false,"failure_reason":"multiple_json_blocks","fields_passed":0,"fields_total":6,"missed_fields":["d1_am","d1_pm","d2_am","d2_pm","d3_am","d3_pm"],"output_issue":"multiple_json_blocks","partial_pct":0.0},"qwen3.8:27b":{"exact_pass":false,"failure_reason":"partial","fields_passed":3,"fields_total":6,"missed_fields":["d1_am","d2_am","d2_pm"],"output_issue":null,"partial_pct":50.0}},"task_id":"ex-ar-06","tier":2,"title":"Three-day boathouse dock roster"},{"category":"advanced_reasoning","expected_sha256":{"backup_n2":"ffa05adc34faf77ee879d3e8b7185913d3cf904f2d11866045d2230d9e187db0","backup_n4":"bc2b912f86939c366ccf68f1f315c18ecb6d7ffcdd5f8e466d1587c68f2e31f0","n1":"bc2b912f86939c366ccf68f1f315c18ecb6d7ffcdd5f8e466d1587c68f2e31f0","n2":"7b8f2b85feed6127ff9af15ddfda8bef5b956a8f9cd1ad0ee30878be4b0a72b7","n3":"ffa05adc34faf77ee879d3e8b7185913d3cf904f2d11866045d2230d9e187db0","n4":"95eb6b2241f2bc5ac024866dd34909c4eb975e9a6453ab151c489509b99d58ff"},"focus_area":"constraints","outcome":"split","prompt":"Four club observers (Hana, Kofi, Lina, Mateo) fill 4 consecutive lead slots (n1, n2, n3, n4) \u2014 one each \u2014 plus backup observers on n2 and n4 (a night's backup must differ from that night's lead).\nConstraints:\n1. Each observer leads exactly 1 night.\n2. Lina cannot lead n1 or n2.\n3. Mateo leads immediately after Kofi (night[Mateo] = night[Kofi] + 1).\n4. Hana cannot lead n4 (she may still serve as backup on n4).\n5. Kofi cannot lead n1.\n6. Backup on n2 must be someone who did NOT lead n1 or n2 and is NOT Lina.\n7. Backup on n4 must be the observer who led n1.\n\nReturn ONLY a JSON object with these keys and types (values are observer names):\n- \"n1\": string\n- \"n2\": string\n- \"n3\": string\n- \"n4\": string\n- \"backup_n2\": string\n- \"backup_n4\": string","response_fields":{"backup_n2":"str","backup_n4":"str","n1":"str","n2":"str","n3":"str","n4":"str"},"results":{"hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M":{"exact_pass":false,"failure_reason":"partial","fields_passed":1,"fields_total":6,"missed_fields":["backup_n2","backup_n4","n1","n2","n3"],"output_issue":null,"partial_pct":16.67},"qwen3.8:27b":{"exact_pass":true,"failure_reason":"ok","fields_passed":6,"fields_total":6,"missed_fields":[],"output_issue":null,"partial_pct":100.0}},"task_id":"ex-ar-07","tier":2,"title":"Four-night observatory lead schedule"},{"category":"advanced_reasoning","expected_sha256":{"bay_1_team":"edd2ea211b62472b9dc65ad5b27d7ed0f905415a13cc2701438568c5a4a0ca31","bay_3_sensor":"662b9dfe0eb3a81a47a5af440ba62faab62a1c2b80d8c5dcec44424574e54da9","sonar_mass_kg":"3e1948798e02e919913cd1b069a9f1c270d1ec0e7c510b33a385807fe73e930f","vision_bay":"b47e22133c67168abb78cea1e14c4ed42df157dbb6b84980c9b1574697add07a"},"focus_area":"constraints","outcome":"shared_miss","prompt":"Four robotics club teams (Apex, Bolt, Crest, Drift) park in dock bays numbered 1 to 4 left-to-right (one team per bay). Each team has a UNIQUE sensor {lidar, sonar, thermal, vision} and UNIQUE bot mass {10, 12, 14, 16} kg.\nClues:\n1. The lidar bot sits in the bay immediately to the right of Drift (bay[lidar] = bay[Drift] + 1).\n2. The two bots in bays 1 and 2 have a combined mass of exactly 22 kg.\n3. The thermal bot is exactly 2 kg heavier than Crest (mass[thermal] = mass[Crest] + 2).\n4. Exclusive OR: either Apex uses sonar OR Apex is in bay 4, but NOT both.\n5. Bolt is strictly lighter than the vision bot AND Bolt sits in an even-numbered bay (2 or 4).\n6. The sonar bot is separated from the 16 kg bot by exactly one bay (|bay[sonar] - bay[16 kg]| = 2).\n7. Apex is strictly heavier than Drift.\n\nReturn ONLY a JSON object with these keys and types:\n- \"bay_1_team\": string (one of Apex, Bolt, Crest, Drift)\n- \"bay_3_sensor\": string (one of lidar, sonar, thermal, vision)\n- \"sonar_mass_kg\": integer (one of 10, 12, 14, 16)\n- \"vision_bay\": integer (one of 1, 2, 3, 4)","response_fields":{"bay_1_team":"str","bay_3_sensor":"str","sonar_mass_kg":"int","vision_bay":"int"},"results":{"hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M":{"exact_pass":false,"failure_reason":"partial","fields_passed":1,"fields_total":4,"missed_fields":["bay_1_team","sonar_mass_kg","vision_bay"],"output_issue":null,"partial_pct":25.0},"qwen3.8:27b":{"exact_pass":false,"failure_reason":"partial","fields_passed":3,"fields_total":4,"missed_fields":["vision_bay"],"output_issue":null,"partial_pct":75.0}},"task_id":"ex-ar-08","tier":3,"title":"Four-bay robotics dock constraint puzzle"},{"category":"advanced_reasoning","expected_sha256":{"andes_roaster":"ff7963a8868758436b1d7448a05c7350d99461fdf678cd25b0aee43b5ab553c0","briar_rank":"cbe0b0618736b2cbebe43f4918d9b7c490ccc60c5f0544fbcf21ff69fa813e1e","island_grind":"34c0a51450476685015ffee0f5ff6962d00a9c1154669a05e988ec7b1acfd7ac","rank3_origin":"4d092efa88508092a361cbf8cb9ee5dcbed20972f767ef5d966ed9122f83bc4b"},"focus_area":"constraints","outcome":"split","prompt":"Four fictional roasters (Alder, Briar, Cove, Dune) each enter a UNIQUE bean origin {Andes, Highland, Island, Valley}, UNIQUE roast level rank {1=light, 2=medium, 3=dark, 4=espresso}, and UNIQUE grind coarseness {fine, med, coarse, french}.\nClues:\n1. Briar uses Highland beans.\n2. Cove uses coarse grind.\n3. The Island roaster has roast rank strictly higher than Alder.\n4. Dune has roast rank 3 (dark) and uses fine grind.\n5. The Valley roaster has roast rank 4 (espresso).\n6. Alder's roast rank is exactly 1 lower than Briar's roast rank.\n7. Cove does NOT use Andes beans.\n8. Highland is NOT paired with med grind.\n\nReturn ONLY a JSON object with these keys and types:\n- \"andes_roaster\": string (roaster name)\n- \"briar_rank\": integer (one of 1, 2, 3, 4)\n- \"island_grind\": string (one of fine, med, coarse, french)\n- \"rank3_origin\": string (one of Andes, Highland, Island, Valley)","response_fields":{"andes_roaster":"str","briar_rank":"int","island_grind":"str","rank3_origin":"str"},"results":{"hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M":{"exact_pass":false,"failure_reason":"partial","fields_passed":1,"fields_total":4,"missed_fields":["andes_roaster","island_grind","rank3_origin"],"output_issue":null,"partial_pct":25.0},"qwen3.8:27b":{"exact_pass":true,"failure_reason":"ok","fields_passed":4,"fields_total":4,"missed_fields":[],"output_issue":null,"partial_pct":100.0}},"task_id":"ex-ar-09","tier":3,"title":"Four-roaster coffee tasting matrix"},{"category":"advanced_reasoning","expected_sha256":{"b2_start_h":"cbe0b0618736b2cbebe43f4918d9b7c490ccc60c5f0544fbcf21ff69fa813e1e","b3_start_h":"cbe0b0618736b2cbebe43f4918d9b7c490ccc60c5f0544fbcf21ff69fa813e1e","b4_start_h":"91050c539fa78db290c4e4bbe943aba6bc860a0490ce50518623d9b0ea47a920","makespan_h":"67cc70a50ac9561c11150a9a6ba65bc5d98dec45c8e379903b386b85342b6f43"},"focus_area":"optimization","outcome":"shared_miss","prompt":"Five integer-hour bike build tasks (B1..B5) run on two identical mechanic bays starting at hour 0 (non-preemptive).\nDurations and prerequisites:\n- B1 (strip frame): 2 h, no prereq\n- B2 (front wheel & hub rebuild): 4 h, prereq B1\n- B3 (mount drivetrain): 2 h, prereq B1\n- B4 (true rear wheel): 2 h, prereq B3\n- B5 (final brake check): 1 h, prereqs B2 and B4\nExtra constraints:\n- B2 and B4 share the single truing stand, so they cannot overlap.\n- During hour [4, 5) ONLY 1 mechanic bay is open (the other mechanic takes a mandatory break).\nAmong all minimum-makespan feasible schedules where B2 runs before B4, report the unique minimum makespan and start hours of B2, B3, and B4.\n\nReturn ONLY a JSON object with these keys and types:\n- \"makespan_h\": integer (hours)\n- \"b2_start_h\": integer (hour)\n- \"b3_start_h\": integer (hour)\n- \"b4_start_h\": integer (hour)","response_fields":{"b2_start_h":"int","b3_start_h":"int","b4_start_h":"int","makespan_h":"int"},"results":{"hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M":{"exact_pass":false,"failure_reason":"partial","fields_passed":2,"fields_total":4,"missed_fields":["b4_start_h","makespan_h"],"output_issue":null,"partial_pct":50.0},"qwen3.8:27b":{"exact_pass":false,"failure_reason":"invalid_json","fields_passed":0,"fields_total":4,"missed_fields":["b2_start_h","b3_start_h","b4_start_h","makespan_h"],"output_issue":"token_limit","partial_pct":0.0}},"task_id":"ex-ar-10","tier":3,"title":"Bicycle co-op schedule with truing stand"},{"category":"resource_planning","expected_sha256":{"feasible":"4026e0ec651f149cd7e4c2133c1e3af3377ac83debaf6af139fdb09b031f95bb","herb_cycles":"c58cbc1e042c3c5c90b148a8dad8fcf21354ed75bf40bab2bd0e2514b155c02f","lawn_cycles":"b47e22133c67168abb78cea1e14c4ed42df157dbb6b84980c9b1574697add07a","water_left_l":"89718a01f90ba88e8cc406d44790fc6f8dd816a0a93fe517fa9fcf5dde514a08"},"focus_area":"optimization","outcome":"split","prompt":"A greenhouse cistern starts with 95 L of rainwater. Hard rule: keep AT LEAST 20 L reserve at all times.\nOriginal plan needed 2 orchid cycles; REVISED hot spell requires 3 orchid cycles.\nLoads (strict priority order, integer cycles only):\n- Orchid misting (mandatory, 3 cycles): 15 L/cycle\n- Herb beds (second priority, max 3 cycles): 8 L/cycle\n- Lawn patch (lowest priority, max 4 cycles): 5 L/cycle\nFirst run all 3 orchid cycles, then run as many full herb cycles as usable water permits, then as many full lawn cycles as remain.\nReport feasible (can all 3 mandatory orchid cycles run without dropping below 20 L?), herb_cycles, lawn_cycles, and water_left_l.\n\nReturn ONLY a JSON object with these keys and types:\n- \"feasible\": boolean\n- \"herb_cycles\": integer (cycles)\n- \"lawn_cycles\": integer (cycles)\n- \"water_left_l\": integer (liters)","response_fields":{"feasible":"bool","herb_cycles":"int","lawn_cycles":"int","water_left_l":"int"},"results":{"hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M":{"exact_pass":true,"failure_reason":"ok","fields_passed":4,"fields_total":4,"missed_fields":[],"output_issue":null,"partial_pct":100.0},"qwen3.8:27b":{"exact_pass":false,"failure_reason":"partial","fields_passed":2,"fields_total":4,"missed_fields":["lawn_cycles","water_left_l"],"output_issue":null,"partial_pct":50.0}},"task_id":"ex-rp-01","tier":1,"title":"Greenhouse rainwater prioritized irrigation"},{"category":"resource_planning","expected_sha256":{"ending_mah":"c862955a57f33c9bd483ecbbe3c36113df0a49797739f948cd52f74d563b92bf","feasible":"d5262f6a948baece56c6f0d8f912125417df9a90fb29f533396498cc1da92137","margin_above_floor_mah":"d4142c66d5c9dfe8b34fbecad213d832ff1eed854e96715cc8ad4a56c703c4da","total_draw_mah":"cab976391eb1cc1d419bfd5378c4f7cbfe8dfcf762275a369a5eb038e2dbe314"},"focus_area":"arithmetic_verification","outcome":"both_solved","prompt":"A model-glider club starts with a 4000 mAh field charging bank. Keep AT LEAST 800 mAh (20%) reserve floor.\nOriginal flying plan drew 1440 mAh in the morning and 1440 mAh in the afternoon.\nREVISED headwind adds +25% draw to BOTH sessions (multiply each by 1.25; exact integer mAh).\nA folding solar panel adds 300 mAh once at midday (bank capped at 4000 mAh).\nOrder of events: morning draw runs first, then solar is credited (capped at 4000 mAh), then afternoon draw runs.\nEven if infeasible, still compute full total_draw_mah, ending_mah (clamped at 0 only if negative), and margin_above_floor_mah = ending_mah - 800 (negative means shortfall below the 800 mAh floor).\nfeasible is true only if bank stays >= 800 mAh after morning draw AND at end of day.\n\nReturn ONLY a JSON object with these keys and types:\n- \"total_draw_mah\": integer (mAh)\n- \"ending_mah\": integer (mAh)\n- \"margin_above_floor_mah\": integer (signed mAh, negative if shortfall)\n- \"feasible\": boolean","response_fields":{"ending_mah":"int","feasible":"bool","margin_above_floor_mah":"int","total_draw_mah":"int"},"results":{"hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M":{"exact_pass":true,"failure_reason":"ok","fields_passed":4,"fields_total":4,"missed_fields":[],"output_issue":null,"partial_pct":100.0},"qwen3.8:27b":{"exact_pass":true,"failure_reason":"ok","fields_passed":4,"fields_total":4,"missed_fields":[],"output_issue":null,"partial_pct":100.0}},"task_id":"ex-rp-02","tier":1,"title":"Model club LiPo field pack rotation"},{"category":"resource_planning","expected_sha256":{"min_cost":"df2d35083108f9b2ce8b27047314c746441aef52766ca3a738c330f0e3ccde42","silica":"cbe0b0618736b2cbebe43f4918d9b7c490ccc60c5f0544fbcf21ff69fa813e1e","spar":"669b4c24c93570eb1df6701e382789cb22aeb1d5b23911779997f87e898dcb5c","talc":"fd5a1bd7edca9cbb011ef0f2f8eed1d61fe80c32d05e2c37759caa1d9cb396da"},"focus_area":"optimization","outcome":"split","prompt":"A pottery studio needs AT LEAST 50 binder units for a kiln firing. Integer bags only:\n- Talc: 10 binder units, $6/bag (max stock 4 bags)\n- Spar: 15 binder units, originally $10/bag \u2014 REVISED supplier price: $11/bag (max stock 3 bags)\n- Silica: 5 binder units, $4/bag (max stock 6 bags)\nHard rules: total budget <= $42, and you MUST purchase AT LEAST 1 Silica bag and count its 5 binder units toward the >= 50 binder requirement and $42 budget.\nFind the unique combination meeting >= 50 binder units at MINIMUM total cost.\n\nReturn ONLY a JSON object with these keys and types:\n- \"talc\": integer (bags)\n- \"spar\": integer (bags)\n- \"silica\": integer (bags)\n- \"min_cost\": integer (dollars)","response_fields":{"min_cost":"int","silica":"int","spar":"int","talc":"int"},"results":{"hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M":{"exact_pass":true,"failure_reason":"ok","fields_passed":4,"fields_total":4,"missed_fields":[],"output_issue":null,"partial_pct":100.0},"qwen3.8:27b":{"exact_pass":false,"failure_reason":"invalid_json","fields_passed":0,"fields_total":4,"missed_fields":["min_cost","silica","spar","talc"],"output_issue":"token_limit","partial_pct":0.0}},"task_id":"ex-rp-03","tier":1,"title":"Pottery studio glaze raw-material mix"},{"category":"resource_planning","expected_sha256":{"feasible":"d5262f6a948baece56c6f0d8f912125417df9a90fb29f533396498cc1da92137","gas_left_if_forced_tenths":"2e6db085e6911428c687857c4edcd31b9b965c19b3ddb014cf08945f8eb72845","mandatory_shortfall_tenths":"3e1948798e02e919913cd1b069a9f1c270d1ec0e7c510b33a385807fe73e930f","roll_trays":"669b4c24c93570eb1df6701e382789cb22aeb1d5b23911779997f87e898dcb5c"},"focus_area":"arithmetic_verification","outcome":"split","prompt":"A bakery starts with 140 tenths-of-a-kg (14.0 kg) of oven gas and must keep AT LEAST 30 tenths (3.0 kg) reserve.\nOriginal morning bake needed 4 sourdough batches; REVISED catering order requires 6 sourdough batches (mandatory).\nGas use per integer batch:\n- Sourdough batch (mandatory, 6 batches): 20 tenths (2.0 kg)/batch\n- Roll tray (optional, max 4): 10 tenths (1.0 kg)/tray\nCheck whether usable gas (140 - 30 = 110 tenths) can cover the mandatory 6 sourdough batches.\nIf infeasible, report feasible: false, roll_trays: 0, mandatory_shortfall_tenths = (mandatory_needed - usable_gas), and gas_left_if_forced_tenths = max(0, 140 - mandatory_needed).\n\nReturn ONLY a JSON object with these keys and types:\n- \"feasible\": boolean\n- \"roll_trays\": integer (trays)\n- \"mandatory_shortfall_tenths\": integer (tenths of kg, 0 if feasible)\n- \"gas_left_if_forced_tenths\": integer (tenths of kg)","response_fields":{"feasible":"bool","gas_left_if_forced_tenths":"int","mandatory_shortfall_tenths":"int","roll_trays":"int"},"results":{"hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M":{"exact_pass":true,"failure_reason":"ok","fields_passed":4,"fields_total":4,"missed_fields":[],"output_issue":null,"partial_pct":100.0},"qwen3.8:27b":{"exact_pass":false,"failure_reason":"partial","fields_passed":1,"fields_total":4,"missed_fields":["feasible","mandatory_shortfall_tenths","roll_trays"],"output_issue":null,"partial_pct":25.0}},"task_id":"ex-rp-04","tier":2,"title":"Bakery oven gas tank revised catering order"},{"category":"resource_planning","expected_sha256":{"clip_packs":"669b4c24c93570eb1df6701e382789cb22aeb1d5b23911779997f87e898dcb5c","min_cost":"4ebc9004c02d6c756d0bc4397437f60f363fc98618c59d8e7a59911dc64faf12","short_kits":"cbe0b0618736b2cbebe43f4918d9b7c490ccc60c5f0544fbcf21ff69fa813e1e","spool_kits":"b47e22133c67168abb78cea1e14c4ed42df157dbb6b84980c9b1574697add07a"},"focus_area":"optimization","outcome":"shared_miss","prompt":"A radio club needs AT LEAST 40 meters of outdoor coax AND AT LEAST 8 grounding clips. Integer packs only:\n- Short kit (10 m coax + 3 clips): $9/kit (max 3 kits)\n- Spool kit (20 m coax + 2 clips): $15/kit (max 2 kits)\n- Clip pack (0 m coax + 4 clips): originally $4/pack \u2014 REVISED price: $5/pack (max 3 packs)\nTotal budget cap is $40. Find the unique combination meeting BOTH >= 40 m coax AND >= 8 clips at MINIMUM total cost.\n\nReturn ONLY a JSON object with these keys and types:\n- \"short_kits\": integer (kits)\n- \"spool_kits\": integer (kits)\n- \"clip_packs\": integer (packs)\n- \"min_cost\": integer (dollars)","response_fields":{"clip_packs":"int","min_cost":"int","short_kits":"int","spool_kits":"int"},"results":{"hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M":{"exact_pass":false,"failure_reason":"partial","fields_passed":2,"fields_total":4,"missed_fields":["min_cost","spool_kits"],"output_issue":null,"partial_pct":50.0},"qwen3.8:27b":{"exact_pass":false,"failure_reason":"partial","fields_passed":2,"fields_total":4,"missed_fields":["clip_packs","min_cost"],"output_issue":null,"partial_pct":50.0}},"task_id":"ex-rp-05","tier":2,"title":"Radio club mast cable and clip order"},{"category":"resource_planning","expected_sha256":{"fragile_used":"cbe0b0618736b2cbebe43f4918d9b7c490ccc60c5f0544fbcf21ff69fa813e1e","max_score":"2fb915cb9237cfa52c5bc3a7e6accc46e3eb371c16e40a3f14190e5c4e0b9f2d","total_volume_l":"e16a4ed8311d7ab94e54e0078371d96734c01f8ab456bbe5382f1cac592170ff","total_weight_kg":"adc1f89212bd45caa0f7f7f9e55a30ecbfc3a3202e536f30b20cd30950e6ee35"},"focus_area":"optimization","outcome":"shared_miss","prompt":"Pack a museum transfer van. Limits after REVISED axle check: weight <= 75 kg, volume <= 55 L, AND at most 2 fragile-slot crates total (only Glass and Lamp count as fragile!).\nInteger crate counts:\n- Centerpiece (mandatory: >= 1, max 2, non-fragile): 18 kg, 12 L, display score 22\n- Glass (0..2, FRAGILE): 12 kg, 10 L, display score 16\n- Lamp (0..2, FRAGILE): 8 kg, 8 L, display score 12\n- Print (0..3, non-fragile): 10 kg, 11 L, display score 11\n- Frame (0..2, non-fragile): 14 kg, 14 L, display score 13\nMaximize total display score within weight, volume, fragile-slot, and Centerpiece >= 1 limits.\n\nReturn ONLY a JSON object with these keys and types:\n- \"max_score\": integer\n- \"total_weight_kg\": integer (kg)\n- \"total_volume_l\": integer (liters)\n- \"fragile_used\": integer (crates)","response_fields":{"fragile_used":"int","max_score":"int","total_volume_l":"int","total_weight_kg":"int"},"results":{"hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M":{"exact_pass":false,"failure_reason":"wrong_answer","fields_passed":0,"fields_total":4,"missed_fields":["fragile_used","max_score","total_volume_l","total_weight_kg"],"output_issue":null,"partial_pct":0.0},"qwen3.8:27b":{"exact_pass":false,"failure_reason":"partial","fields_passed":1,"fields_total":4,"missed_fields":["max_score","total_volume_l","total_weight_kg"],"output_issue":null,"partial_pct":25.0}},"task_id":"ex-rp-06","tier":2,"title":"Museum artifact crate van load"},{"category":"resource_planning","expected_sha256":{"banner_runs":"cbe0b0618736b2cbebe43f4918d9b7c490ccc60c5f0544fbcf21ff69fa813e1e","combo_runs":"669b4c24c93570eb1df6701e382789cb22aeb1d5b23911779997f87e898dcb5c","min_cost":"5cb05565cc4dae5c24fd9de9e031acc77042af615a1ced9c00b1690fa70b0a77","poster_runs":"c58cbc1e042c3c5c90b148a8dad8fcf21354ed75bf40bab2bd0e2514b155c02f"},"focus_area":"optimization","outcome":"split","prompt":"Complete an afternoon print-shop run within <= 60 press minutes and <= $60 ink budget.\nMUST include ALL 2 expiring pre-inked stencil jobs today (fixed requirement).\nTargets: >= 28 posters AND >= 10 banners.\nInteger batches:\n- Stencil (MUST take ALL 2): 4 posters, 1 banner, 5 min, $4/batch\n- Poster run (0..4): 8 posters, 0 banners, 10 min, $6/batch\n- Combo run (0..4): 5 posters, 3 banners, 12 min, $8/batch\n- Banner run (0..4): 0 posters, 4 banners, 9 min, $5/batch\nFind the MINIMUM total cost (including the 2 required stencil batches) meeting posters, banners, and press-time limits.\n\nReturn ONLY a JSON object with these keys and types:\n- \"min_cost\": integer (dollars)\n- \"poster_runs\": integer (batches)\n- \"combo_runs\": integer (batches)\n- \"banner_runs\": integer (batches)","response_fields":{"banner_runs":"int","combo_runs":"int","min_cost":"int","poster_runs":"int"},"results":{"hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M":{"exact_pass":true,"failure_reason":"ok","fields_passed":4,"fields_total":4,"missed_fields":[],"output_issue":null,"partial_pct":100.0},"qwen3.8:27b":{"exact_pass":false,"failure_reason":"wrong_answer","fields_passed":0,"fields_total":4,"missed_fields":["banner_runs","combo_runs","min_cost","poster_runs"],"output_issue":null,"partial_pct":0.0}},"task_id":"ex-rp-07","tier":2,"title":"Print-shop afternoon press and ink run"},{"category":"resource_planning","expected_sha256":{"cold_used":"c58cbc1e042c3c5c90b148a8dad8fcf21354ed75bf40bab2bd0e2514b155c02f","max_value":"e16933903234aeb1798bc6ca1cc2a43d0d889f1db71140017563f24a496ecae5","slots_used":"a6abe6506e94a095d028c434bf4817bf97fa4626e799586bebd0aaeaaa4d5973","total_weight_kg":"11c4f101bae5cf007e49734812188c025374970f7e681154d4f723e5c0e1ca83"},"focus_area":"optimization","outcome":"shared_miss","prompt":"Load an orchard cart to the farmers market. REVISED damaged wheel lowers weight cap from 110 kg to 90 kg.\nOther limits: total crate slots <= 7, AND cold-bin slots <= 3 (only Berry and Fig require cold bins!).\nInteger bin counts:\n- Berry (0..2, COLD): 14 kg, 1 slot, value $24\n- Fig (0..2, COLD): 10 kg, 1 slot, value $19\n- Apple (0..3, ambient): 22 kg, 2 slots, value $28\n- Pear (0..3, ambient): 16 kg, 1 slot, value $20\nMaximize total market value (dollars) subject to weight <= 90 kg, slots <= 7, and cold bins <= 3.\n\nReturn ONLY a JSON object with these keys and types:\n- \"max_value\": integer (dollars)\n- \"total_weight_kg\": integer (kg)\n- \"slots_used\": integer (slots)\n- \"cold_used\": integer (bins)","response_fields":{"cold_used":"int","max_value":"int","slots_used":"int","total_weight_kg":"int"},"results":{"hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M":{"exact_pass":false,"failure_reason":"partial","fields_passed":1,"fields_total":4,"missed_fields":["cold_used","max_value","total_weight_kg"],"output_issue":null,"partial_pct":25.0},"qwen3.8:27b":{"exact_pass":false,"failure_reason":"partial","fields_passed":3,"fields_total":4,"missed_fields":["max_value"],"output_issue":null,"partial_pct":75.0}},"task_id":"ex-rp-08","tier":3,"title":"Orchard harvest cart multi-limit load"},{"category":"resource_planning","expected_sha256":{"croissant":"b47e22133c67168abb78cea1e14c4ed42df157dbb6b84980c9b1574697add07a","focaccia":"b47e22133c67168abb78cea1e14c4ed42df157dbb6b84980c9b1574697add07a","galette":"cbe0b0618736b2cbebe43f4918d9b7c490ccc60c5f0544fbcf21ff69fa813e1e","min_cost":"1a1b2555020b6d06be9d84dcd40c8cf2546a430baf138ece3d6fd8d52d07e2ec"},"focus_area":"optimization","outcome":"shared_miss","prompt":"Plan morning bakes with ONE mandatory expiring starter batch today.\nCaps: mixer time <= 45 min AND oven time <= 68 min.\nTargets: >= 36 total servings AND >= 14 savory servings.\nInteger batches:\n- Starter (MUST take ALL 1): 6 servings (0 savory), 5 min mixer, 10 min oven, $3\n- Focaccia (0..3): 8 servings (8 savory), 10 min mixer, 15 min oven, $7\n- Croissant (0..3): 10 servings (0 savory), 12 min mixer, 12 min oven, $8\n- Galette (0..3): 6 servings (6 savory), 8 min mixer, 14 min oven, $5\nFind the unique combination meeting >= 36 servings, >= 14 savory, mixer <= 45 min, oven <= 68 min at MINIMUM total cost.\n\nReturn ONLY a JSON object with these keys and types:\n- \"min_cost\": integer (dollars)\n- \"focaccia\": integer (batches)\n- \"croissant\": integer (batches)\n- \"galette\": integer (batches)","response_fields":{"croissant":"int","focaccia":"int","galette":"int","min_cost":"int"},"results":{"hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M":{"exact_pass":false,"failure_reason":"partial","fields_passed":1,"fields_total":4,"missed_fields":["focaccia","galette","min_cost"],"output_issue":null,"partial_pct":25.0},"qwen3.8:27b":{"exact_pass":false,"failure_reason":"partial","fields_passed":1,"fields_total":4,"missed_fields":["focaccia","galette","min_cost"],"output_issue":null,"partial_pct":25.0}},"task_id":"ex-rp-09","tier":3,"title":"Bakery morning dual-limit mixer and oven plan"},{"category":"resource_planning","expected_sha256":{"ending_wh":"4aa9258ddadb700e05fa455bc1db0a59430743932f9dc536233840abd1f18530","feasible":"4026e0ec651f149cd7e4c2133c1e3af3377ac83debaf6af139fdb09b031f95bb","min_wh_seen":"4aa9258ddadb700e05fa455bc1db0a59430743932f9dc536233840abd1f18530","total_draw_wh":"3ff8d11839944c055f0c27375dbb3c87d000a2e8701d46020f60384296609c48"},"focus_area":"arithmetic_verification","outcome":"split","prompt":"A field weather station runs 24 hours off a 2400 Wh battery bank (starts full at 2400 Wh). Floor: bank must stay >= 480 Wh (20% SOC) at all checked moments.\nOriginal sensor draw was 80 Wh/h; REVISED cold snap adds +25% draw (multiply by 1.25 -> 100 Wh/h).\nSolar pulses (cap bank at 2400 Wh immediately when each pulse is credited):\n- Pulse 1 right after hour 6: +700 Wh\n- Pulse 2 right after hour 14: +600 Wh\nCheck energy at hour 6 (before and after Pulse 1), hour 14 (before and after Pulse 2), and hour 24.\nReport total_draw_wh, min_wh_seen (lowest value among those checkpoints before clipping/ending), ending_wh at hour 24, and feasible (min_wh_seen >= 480).\n\nReturn ONLY a JSON object with these keys and types:\n- \"total_draw_wh\": integer (Wh)\n- \"min_wh_seen\": integer (Wh)\n- \"ending_wh\": integer (Wh)\n- \"feasible\": boolean","response_fields":{"ending_wh":"int","feasible":"bool","min_wh_seen":"int","total_draw_wh":"int"},"results":{"hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M":{"exact_pass":true,"failure_reason":"ok","fields_passed":4,"fields_total":4,"missed_fields":[],"output_issue":null,"partial_pct":100.0},"qwen3.8:27b":{"exact_pass":false,"failure_reason":"partial","fields_passed":2,"fields_total":4,"missed_fields":["ending_wh","min_wh_seen"],"output_issue":null,"partial_pct":50.0}},"task_id":"ex-rp-10","tier":3,"title":"Weather-station dual-pulse solar battery bank"},{"category":"multi_document_investigation","expected_sha256":{"evidence_ids":"154d077d4e489d169e8d75e523033ca8d56ca7e7c95ad99d8b47f0a41cc836e8","has_unsigned_note":"4026e0ec651f149cd7e4c2133c1e3af3377ac83debaf6af139fdb09b031f95bb","net_packets":"95be54c4fecca1e2fa766c630b270dd156bf7dace82ae27e211a5b1323eda11b"},"focus_area":"arithmetic_verification","outcome":"shared_miss","prompt":"Reconcile net usable packets on hand for Main Branch Lot B as of 2026-12-10 17:00.\nUnit conversion: 1 pack = 10 packets.\nArithmetic rules: Apply only signed, non-VOID records in scope dated <= 2026-12-10 17:00. A later signed correction referencing an earlier slip supersedes that slip's quantity (do not double-count both); a signed reversal offsets the referenced transaction. Non-authoritative notes do not alter stock.\nCitation rule (evidence_ids): Cite ALL signed, non-VOID records dated <= cutoff that belong to the target scope, including records inheriting scope by referencing an in-scope slip and including earlier records that were later reversed or superseded (audit trail, even when net arithmetic impact is zero or replaced). Exclude other branches/lots, VOID slips, non-authoritative notes, and records dated after cutoff.\nSet has_unsigned_note to true if any unsigned note referencing the target scope is dated <= cutoff.\n\n[DOC-01] 2026-12-01 09:00 | Signed Main Branch Ledger #SL-1: Lot B opening = 12 packs.\n[DOC-02] 2026-12-02 11:00 | Signed West Branch Ledger #WB-9: Lot B2 opening = 85 packets.\n[DOC-03] 2026-12-03 14:15 | Signed Main Branch Restock #SL-2: Added 4 packs to Lot B.\n[DOC-04] 2026-12-04 10:00 | Signed Main Branch Checkout #SL-3: Issued 25 packets from Lot B.\n[DOC-05] 2026-12-05 15:30 | Signed Reversal #SL-3R (re: #SL-3): Full reversal; all issued units returned unopened.\n[DOC-06] 2026-12-06 16:00 | Unsigned sticky note on drawer: \"Maybe borrowed 10 packets from Lot B?\"\n[DOC-07] 2026-12-07 09:30 | Signed Correction #SL-2C (re: #SL-2): Supersedes #SL-2 quantity; actual received was 3 packs plus 2 loose packets.\n[DOC-08] 2026-12-09 13:00 | Signed Main Branch Discard #SL-4: Discarded 14 damp packets from Lot B.\n\nReturn ONLY a JSON object with these keys and types:\n- \"net_packets\": integer (packets)\n- \"has_unsigned_note\": boolean\n- \"evidence_ids\": array of strings (document IDs, order ignored)","response_fields":{"evidence_ids":"str_set","has_unsigned_note":"bool","net_packets":"int"},"results":{"hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M":{"exact_pass":false,"failure_reason":"partial","fields_passed":2,"fields_total":3,"missed_fields":["net_packets"],"output_issue":null,"partial_pct":66.67},"qwen3.8:27b":{"exact_pass":false,"failure_reason":"partial","fields_passed":2,"fields_total":3,"missed_fields":["net_packets"],"output_issue":null,"partial_pct":66.67}},"task_id":"ex-md-01","tier":1,"title":"Seed library Lot B packet inventory"},{"category":"multi_document_investigation","expected_sha256":{"cedar_bf":"54ff0d9887b0c9a42cd6be0d1254dbadc26d1ab5a2d1efda7347975a82ce684b","evidence_ids":"c14778e1e93dcfb1246024c9069211e372be8bfea09347f82b8fd977a612715d","shortfall_below_400_bf":"b1ae2842d2b68e57a55856a60dc2337e009f99d3bea8e9a9ca0cb0f47751a2cd"},"focus_area":"arithmetic_verification","outcome":"shared_miss","prompt":"Calculate verified Cedar board-feet (bf) on hand in Main Yard for reporting window 2026-12-01 through 2026-12-10 inclusive, and shortfall_below_400_bf = max(0, 400 - cedar_bf).\nUnit conversion: 1 bundle = 25 bf.\nArithmetic rules: Apply only signed, non-VOID in-scope records dated within 2026-12-01..2026-12-10. When multiple signed amendments supersede the same base line, only the latest signed amendment governs that line. Percentage returns apply to the effective (post-amendment) quantity of the referenced transaction.\nCitation rule (evidence_ids): Cite ALL signed, non-VOID records dated within the window that belong to Main Yard Cedar, including records inheriting scope by referencing an in-scope slip and including superseded or partially reversed records retained for the audit trail (even when their original figure is replaced or offset in arithmetic). Exclude other species/locations, VOID slips, informal notes, and out-of-window records.\n\n[DOC-01] 2026-12-01 08:00 | Signed Main Yard Tally #Y-10: Cedar opening stock = 20 bundles.\n[DOC-02] 2026-12-02 10:30 | Signed Main Yard Sale #C4: Sold 120 bf Cedar.\n[DOC-03] 2026-12-02 11:00 | Signed Main Yard Sale #P4: Sold 90 bf Pine (batch ref #C4-adj).\n[DOC-04] 2026-12-03 13:00 | Signed Main Yard Transfer #T-2: Moved 3 bundles Cedar to Annex.\n[DOC-05] 2026-12-04 09:30 | Signed Tally Amendment #Y-10C (re: #Y-10): Supersedes opening count; revised total = 480 bf.\n[DOC-06] 2026-12-04 14:20 | Signed Sale Amendment #C4-C (re: #C4): Supersedes quantity; revised total = 4 bundles.\n[DOC-07] 2026-12-05 09:00 | Signed Transfer Reversal #T-2R (re: #T-2): Partial cancellation; 2 bundles returned to Main Yard.\n[DOC-08] 2026-12-06 16:40 | Signed Tally Amendment #Y-10D (re: #Y-10C): Supersedes #Y-10C; recount opening balance = 460 bf.\n[DOC-09] 2026-12-07 11:15 | Signed Return #C4-RET (re: #C4): Returned 25% of the effective #C4 quantity in undamaged condition.\n[DOC-10] 2026-12-11 09:00 | Signed Main Yard Delivery #D-9: Received 4 bundles Cedar.\n\nReturn ONLY a JSON object with these keys and types:\n- \"cedar_bf\": integer (board-feet)\n- \"shortfall_below_400_bf\": integer (board-feet, 0 if at or above 400)\n- \"evidence_ids\": array of strings (document IDs, order ignored)","response_fields":{"cedar_bf":"int","evidence_ids":"str_set","shortfall_below_400_bf":"int"},"results":{"hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M":{"exact_pass":false,"failure_reason":"partial","fields_passed":1,"fields_total":3,"missed_fields":["cedar_bf","shortfall_below_400_bf"],"output_issue":null,"partial_pct":33.33},"qwen3.8:27b":{"exact_pass":false,"failure_reason":"partial","fields_passed":1,"fields_total":3,"missed_fields":["cedar_bf","shortfall_below_400_bf"],"output_issue":null,"partial_pct":33.33}},"task_id":"ex-md-02","tier":2,"title":"Lumber co-op cedar board-feet ledger"},{"category":"multi_document_investigation","expected_sha256":{"evidence_ids":"9aa91453ff6294be2856085937ef2f66cd1b065abfa5332c7a62472ba1b6f9b5","reorder_needed_bags":"172141a7bb135011cb253a27eac427a35f2d82a6f50423acc577d60f392d8bc5","stoneware_bags":"b8d68152a33f3426bd2569ecb52b55267b2db8cc4dd04a62f94dcb4f0eb8c2ce"},"focus_area":"arithmetic_verification","outcome":"shared_miss","prompt":"Compute verified stoneware clay bags on hand at Main Studio as of 2026-12-15 17:00, and reorder_needed_bags = max(0, 75 - stoneware_bags) to reach the 75-bag target reserve.\nUnit conversion: 1 pallet = 12 bags; 1 box = 4 bags.\nArithmetic rules: Apply only signed, non-VOID in-scope records dated <= 2026-12-15 17:00. A signed correction supersedes the referenced slip's quantity. Percentage returns apply to the effective quantity of the referenced slip.\nCitation rule (evidence_ids): Cite ALL signed, non-VOID records dated <= cutoff belonging to Main Studio stoneware (directly or via inherited reference to an in-scope slip), including superseded originals kept for the audit trail. Exclude other studios/clay types, VOID slips, unsigned notes, and records dated after cutoff.\n\n[DOC-01] 2026-12-01 09:00 | Signed Main Studio Count #CS-1: Stoneware opening = 5 pallets.\n[DOC-02] 2026-12-03 10:00 | Signed Main Studio Count #CP-1: Porcelain opening = 25 bags.\n[DOC-03] 2026-12-05 14:00 | Signed Kiln Draw #KD-1: Pulled 4 boxes plus 2 loose bags stoneware for Main Studio.\n[DOC-04] 2026-12-05 14:05 | Slip #KD-1-DUP | Status: VOID | Kiln Draw #KD-1: Pulled 4 boxes plus 2 loose bags stoneware.\n[DOC-05] 2026-12-07 11:30 | Signed Annex Delivery #AX-4: Received 1 pallet stoneware.\n[DOC-06] 2026-12-09 16:00 | Signed Restock #RS-5: Main Studio received 2 pallets stoneware.\n[DOC-07] 2026-12-10 10:30 | Signed Restock Correction #RS-5C (re: #RS-5): Supersedes quantity; actual delivery was 2 pallets plus 1 box.\n[DOC-08] 2026-12-11 12:00 | Signed Return #RS-5R (re: #RS-5): Returned 25% of the effective #RS-5 quantity (cracked).\n[DOC-09] 2026-12-14 15:00 | Unsigned chalkboard note: \"Took 1 box?\"\n[DOC-10] 2026-12-16 09:00 | Signed Kiln Draw #KD-2: Pulled 10 bags stoneware for Main Studio.\n\nReturn ONLY a JSON object with these keys and types:\n- \"stoneware_bags\": integer (bags)\n- \"reorder_needed_bags\": integer (bags, 0 if at or above 75)\n- \"evidence_ids\": array of strings (document IDs, order ignored)","response_fields":{"evidence_ids":"str_set","reorder_needed_bags":"int","stoneware_bags":"int"},"results":{"hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M":{"exact_pass":false,"failure_reason":"partial","fields_passed":1,"fields_total":3,"missed_fields":["reorder_needed_bags","stoneware_bags"],"output_issue":null,"partial_pct":33.33},"qwen3.8:27b":{"exact_pass":false,"failure_reason":"wrong_answer","fields_passed":0,"fields_total":3,"missed_fields":["evidence_ids","reorder_needed_bags","stoneware_bags"],"output_issue":null,"partial_pct":0.0}},"task_id":"ex-md-03","tier":2,"title":"Ceramics studio stoneware clay-bag audit"},{"category":"multi_document_investigation","expected_sha256":{"deposit_amount_usd":"a2722c0821acfa912492502e81d705162e6006c89e0550f6e3ef81404389bd71","evidence_ids":"1861c50b4d46761564a3102d00cea890a923d44b7792d3d8da6bd419b98d73c1","missing_item":"793e64f57f1eaa2231d5aab412bd622d393b8304a9cf5dca2f6c2b0b8c025de0","verdict":"8d1826bcbc515cdb12317ca7911638f50589437dbf0b4d47e11023a614b87b01"},"focus_area":"constraints","outcome":"both_solved","prompt":"Evaluate the deposit refund for renter R. Lin's kayak #K-14 rental #R-204 (checkout 2026-11-10 10:00 PST; UTC-8, so PST = UTC - 8 hours).\nDecision rule: Return \"refund_approved\" ONLY if ALL THREE exist for #R-204: (a) signed deposit receipt, (b) signed undamaged hull check-in dated within 48 hours of checkout, and (c) zero unpaid damage or late fee. There is no filing deadline for submitting a refund request; the 48-hour deadline applies only to the undamaged check-in. Return \"denied\" if a disqualifying fee or late violation is verified; otherwise return \"insufficient_evidence\" when required proof is missing.\nCitation rule (evidence_ids): Cite ALL signed or official automated records belonging to rental #R-204 (directly or via inherited reference to #R-204 or its deposit receipt), including signed status notes and refund requests. Exclude other rentals/renters, VOID slips, and unsigned or informal records.\n\n[DOC-01] 2026-10-10 10:00 PST | Signed Deposit Receipt #D-110 (rental #R-110): R. Lin paid $100 for kayak #K-14.\n[DOC-02] 2026-11-10 10:00 PST | Signed Deposit Receipt #D-204 (rental #R-204): R. Lin paid $120 for kayak #K-14.\n[DOC-03] 2026-11-10 10:15 PST | Signed Deposit Receipt #D-205 (rental #R-205): R. Lim paid $120 for kayak #K-18.\n[DOC-04] 2026-11-11 09:00 PST | Signed Fee Adjustment #F-12 (re: #D-204): $15 late fee waived; balance owed $0.\n[DOC-05] 2026-11-11 16:00 PST | Signed Paddle Fee #F-13 (re: #D-205): $20 paddle replacement billed.\n[DOC-06] 2026-11-12 14:30 UTC | Automated Gate Scan #G-7 (official export, re: #R-204): Kayak #K-14 tag scanned at return dock.\n[DOC-07] 2026-11-12 07:00 PST | Unsigned sticky note on rack: \"K-14 looked fine.\"\n[DOC-08] 2026-11-12 09:30 PST | Signed Manager Note #M-9 (re: #R-204): Signed undamaged hull check-in form has not been completed.\n[DOC-09] 2026-11-12 18:00 PST | Signed Refund Request #RR-4 (re: #D-204): Deposit refund requested for $120.\n[DOC-10] 2026-11-13 08:00 PST | Informal email from neighbor: \"I saw R. Lin bring the boat back early.\"\n\nReturn ONLY a JSON object with these keys and types:\n- \"verdict\": string (one of refund_approved, insufficient_evidence, denied)\n- \"deposit_amount_usd\": integer (dollars)\n- \"missing_item\": string (one of none, deposit_receipt, signed_checkin_form, late_fee_clearance, damage_inspection)\n- \"evidence_ids\": array of strings (document IDs, order ignored)","response_fields":{"deposit_amount_usd":"int","evidence_ids":"str_set","missing_item":"str","verdict":"str"},"results":{"hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M":{"exact_pass":true,"failure_reason":"ok","fields_passed":4,"fields_total":4,"missed_fields":[],"output_issue":null,"partial_pct":100.0},"qwen3.8:27b":{"exact_pass":true,"failure_reason":"ok","fields_passed":4,"fields_total":4,"missed_fields":[],"output_issue":null,"partial_pct":100.0}},"task_id":"ex-md-04","tier":2,"title":"Boathouse kayak deposit refund audit"},{"category":"multi_document_investigation","expected_sha256":{"evidence_ids":"154d077d4e489d169e8d75e523033ca8d56ca7e7c95ad99d8b47f0a41cc836e8","firmware_version":"0377382a366d5da79dba60b1986f9e19196104e34deceb105dd8dbae9097b331","install_date":"a5f7533c5c3439b24300d8febcf0b0db27deb2bebdb0c5637fff15f566e46991","status":"4133769c1d7c227557f35e31d07c196e45d3a9db657578b7e714ec28b94ebc03"},"focus_area":"constraints","outcome":"both_solved","prompt":"Determine the effective firmware_version, operational status, and confirmed install_date (YYYY-MM-DD) for repeater serial RPT-204 as of 2026-12-12 18:00.\nState rules: Consider only signed, non-VOID in-scope records dated <= 2026-12-12 18:00. A newer signed patch/signoff supersedes earlier versions on the same unit; a signed cancellation voids the referenced swap order.\nCitation rule (evidence_ids): Cite ALL signed, non-VOID records dated <= cutoff belonging to RPT-204 (directly or via multi-hop reference to an in-scope record), including earlier superseded logs/patches and cancelled orders together with their cancellation (audit trail, even when not reflected in final state). Exclude other serials (including records inheriting scope from another serial), VOID slips, unverified rumors, and records dated after cutoff.\n\n[DOC-01] 2026-12-01 09:00 | Signed Bench Log #BL-1: RPT-204 running firmware v2.1; passed receive check.\n[DOC-02] 2026-12-02 10:00 | Signed Bench Log #BL-2: RPT-204B running firmware v3.0; installed at Hill Site.\n[DOC-03] 2026-12-04 11:00 | Signed Patch Ticket #PT-5 (re: #BL-1): Upgraded firmware from v2.1 to v2.3.\n[DOC-04] 2026-12-05 14:00 | Signed Swap Order #SW-8: Planned swap of RPT-204 with spare RPT-209.\n[DOC-05] 2026-12-06 08:30 | Signed Cancellation #SW-8C (re: #SW-8): Cancelled order; original unit remains assigned.\n[DOC-06] 2026-12-07 12:00 | Club chat message (unverified): \"Someone flashed RPT-204 to v3.0 last night.\"\n[DOC-07] 2026-12-08 15:00 | Signed Patch Ticket #PT-9 (re: #PT-5): Upgraded firmware from v2.3 to v2.4.\n[DOC-08] 2026-12-09 16:00 | Signed Install Signoff #IS-3: RPT-204 (v2.4) mounted at Ridge Site and verified online.\n[DOC-09] 2026-12-10 10:00 | Signed Patch Ticket #PT-10 (re: #BL-2): Upgraded firmware to v3.1.\n[DOC-10] 2026-12-14 09:00 | Signed Patch Ticket #PT-11: RPT-204 upgraded to v2.5.\n\nReturn ONLY a JSON object with these keys and types:\n- \"firmware_version\": string (format: v followed by major.minor digits)\n- \"status\": string (one of online, offline, swapped, decommissioned)\n- \"install_date\": string (YYYY-MM-DD)\n- \"evidence_ids\": array of strings (document IDs, order ignored)","response_fields":{"evidence_ids":"str_set","firmware_version":"str","install_date":"str","status":"str"},"results":{"hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M":{"exact_pass":true,"failure_reason":"ok","fields_passed":4,"fields_total":4,"missed_fields":[],"output_issue":null,"partial_pct":100.0},"qwen3.8:27b":{"exact_pass":true,"failure_reason":"ok","fields_passed":4,"fields_total":4,"missed_fields":[],"output_issue":null,"partial_pct":100.0}},"task_id":"ex-md-05","tier":2,"title":"Radio club repeater RPT-204 service audit"},{"category":"multi_document_investigation","expected_sha256":{"evidence_ids":"14d14b978ecf7507e4b09f5285d2b344e03393f34618d4035f12ca65c2f4b703","full_12kg_batches":"5d79d40fdfd42594e83fa80c56a5b9a6a77549ee2a06d55d12c66e3c0b33930f","leftover_kg":"91050c539fa78db290c4e4bbe943aba6bc860a0490ce50518623d9b0ea47a920","lot_k1_kg":"4d6ee7580587ee128221ba9e20ce2cac606ad3933f38b851288f68cb3cee8ac4"},"focus_area":"arithmetic_verification","outcome":"shared_miss","prompt":"Calculate net verified green-bean kilograms on hand at the Roastery for Lot K-1 as of 2026-12-18 18:00, plus full_12kg_batches = floor(lot_k1_kg / 12) and leftover_kg = lot_k1_kg mod 12.\nUnit conversion: 1 sack = 15 kg.\nArithmetic rules: Apply only signed, non-VOID in-scope records dated <= 2026-12-18 18:00. When multiple signed amendments supersede the same opening entry, only the latest signed amendment governs. A full cancellation zeroes the referenced draw; a percentage reversal returns that percentage of the referenced transfer to the Roastery.\nCitation rule (evidence_ids): Cite ALL signed, non-VOID records dated <= cutoff belonging to Roastery Lot K-1 (directly or via inherited reference to an in-scope slip), including superseded opening/amendment entries and cancelled or partially reversed records retained for the audit trail. Exclude other lots, VOID slips, informal notes, and records after cutoff.\n\n[DOC-01] 2026-12-01 08:00 | Signed Intake #IN-1: Roastery Lot K-1 opening = 20 sacks.\n[DOC-02] 2026-12-02 09:00 | Signed Intake #IN-2: Roastery Lot K-10 opening = 250 kg.\n[DOC-03] 2026-12-03 10:00 | Signed Roast Draw #RD-1: Pulled 4 sacks from Lot K-1.\n[DOC-04] 2026-12-03 16:00 | Signed Intake Amendment #IN-1C (re: #IN-1): Supersedes #IN-1; revised opening = 285 kg.\n[DOC-05] 2026-12-04 11:00 | Signed Cancellation #RD-1C (re: #RD-1): Cancelled draw; full quantity returned unroasted.\n[DOC-06] 2026-12-05 09:00 | Signed Intake Amendment #IN-1D (re: #IN-1C): Supersedes #IN-1C; final opening weight = 290 kg.\n[DOC-07] 2026-12-06 13:00 | Signed Roast Draw #RD-2: Roasted 3 sacks from Lot K-1.\n[DOC-08] 2026-12-07 14:00 | Signed Roast Draw #RD-3: Roasted 2 sacks from Lot K-2.\n[DOC-09] 2026-12-09 15:00 | Signed Transfer #TR-4: Sent 5 sacks of Lot K-1 to Downtown Cafe.\n[DOC-10] 2026-12-11 16:00 | Signed Partial Reversal #TR-4R (re: #TR-4): Returned 20% of #TR-4 quantity to Roastery.\n[DOC-11] 2026-12-13 12:00 | Signed Moisture Log #ML-1: Lot K-1 shrinkage = 11 kg.\n[DOC-12] 2026-12-19 08:00 | Signed Intake #IN-5: Added 50 kg to Lot K-1.\n\nReturn ONLY a JSON object with these keys and types:\n- \"lot_k1_kg\": integer (kg)\n- \"full_12kg_batches\": integer (batches)\n- \"leftover_kg\": integer (kg)\n- \"evidence_ids\": array of strings (document IDs, order ignored)","response_fields":{"evidence_ids":"str_set","full_12kg_batches":"int","leftover_kg":"int","lot_k1_kg":"int"},"results":{"hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M":{"exact_pass":false,"failure_reason":"partial","fields_passed":2,"fields_total":4,"missed_fields":["leftover_kg","lot_k1_kg"],"output_issue":null,"partial_pct":50.0},"qwen3.8:27b":{"exact_pass":false,"failure_reason":"partial","fields_passed":1,"fields_total":4,"missed_fields":["full_12kg_batches","leftover_kg","lot_k1_kg"],"output_issue":null,"partial_pct":25.0}},"task_id":"ex-md-06","tier":3,"title":"Coffee roastery green-bean Lot K-1 balance"},{"category":"multi_document_investigation","expected_sha256":{"evidence_ids":"c8fd4ed37e4f61a6d5d4e72577c75234116d9c9ab7d087997a97fdfe7cf9059e","net_eligible_usd":"5c9be2b2e60ed0e9011389454a074a5f8573bcf085fce6eab3f7a6735d74553c","over_cap_usd":"eb3dd25a779e96705648b0550f1c7eb7c7e56e0034fe6bb7ac60b1263cde443c","reimbursable_usd":"597de2e6f1be34ae079b1d3965a48910c896b168def268520d1fa7fb51e3b96d"},"focus_area":"arithmetic_verification","outcome":"shared_miss","prompt":"Compute net_eligible_usd, reimbursable_usd, and over_cap_usd for grant code GR-22A within the inclusive window 2026-11-05 through 2026-11-20.\nAccounting rules: Count only signed, non-VOID vendor invoices (not quotes/estimates) and linked charges/credits/reversals in scope dated within 2026-11-05..2026-11-20. When multiple signed notices set the allocation cap, the latest signed notice governs. Percentage credits apply to the effective (post-amendment) total of the referenced invoice. reimbursable_usd = min(net_eligible_usd, effective_cap_usd); over_cap_usd = max(0, net_eligible_usd - effective_cap_usd).\nCitation rule (evidence_ids): Cite ALL signed, non-VOID records dated within the window belonging to GR-22A (directly or via single/multi-hop reference to an in-scope record), including superseded cap/invoice notices and offset charges/reversals kept for the audit trail. Exclude quotes, other grant codes, VOID slips, and out-of-window records.\n\n[DOC-01] 2026-11-01 | Vendor Quote #Q-1: GR-22A microfiche reels estimated $500.\n[DOC-02] 2026-11-04 | Signed Invoice #IV-100 (GR-22A): Prep folder set $60.\n[DOC-03] 2026-11-05 | Signed Grant Cap Notice #GA-1 (GR-22A): Maximum reimbursable allocation = $650.\n[DOC-04] 2026-11-06 | Signed Invoice #IV-101 (GR-22A): Microfiche reels $500.\n[DOC-05] 2026-11-07 | Signed Invoice #IV-102 (GR-22B): Shelving brackets $200.\n[DOC-06] 2026-11-08 | Signed Invoice Amendment #IV-101C (re: #IV-101): Supersedes invoice total; corrected amount = $460.\n[DOC-07] 2026-11-10 | Signed Credit Memo #CM-11 (re: #IV-101): Damaged-reel discount of 10% of the effective #IV-101 total.\n[DOC-08] 2026-11-12 | Signed Invoice #IV-103 (GR-22A): Archival sleeves $210.\n[DOC-09] 2026-11-13 | Signed Shipping Charge #SC-4 (re: #IV-103): Express fee $40.\n[DOC-10] 2026-11-15 | Signed Fee Reversal #SC-4R (re: #SC-4): Full refund of express fee.\n[DOC-11] 2026-11-17 | Signed Grant Cap Amendment #GA-2 (re: #GA-1): Supersedes cap; GR-22A allocation raised to $680.\n[DOC-12] 2026-11-19 | Signed Invoice #IV-104 (GR-22A): Reader bulb kit $130.\n\nReturn ONLY a JSON object with these keys and types:\n- \"net_eligible_usd\": integer (dollars)\n- \"reimbursable_usd\": integer (dollars)\n- \"over_cap_usd\": integer (dollars, 0 if within cap)\n- \"evidence_ids\": array of strings (document IDs, order ignored)","response_fields":{"evidence_ids":"str_set","net_eligible_usd":"int","over_cap_usd":"int","reimbursable_usd":"int"},"results":{"hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M":{"exact_pass":false,"failure_reason":"partial","fields_passed":2,"fields_total":4,"missed_fields":["net_eligible_usd","over_cap_usd"],"output_issue":null,"partial_pct":50.0},"qwen3.8:27b":{"exact_pass":false,"failure_reason":"partial","fields_passed":2,"fields_total":4,"missed_fields":["net_eligible_usd","over_cap_usd"],"output_issue":null,"partial_pct":50.0}},"task_id":"ex-md-07","tier":3,"title":"Library archive grant GR-22A reimbursement"},{"category":"multi_document_investigation","expected_sha256":{"evidence_ids":"d52789059180a36bccd6099cafdb2daeb4a9a9d0defc37dd44720d6105fd3353","full_bins_of_12":"91050c539fa78db290c4e4bbe943aba6bc860a0490ce50518623d9b0ea47a920","loose_tubes":"a6abe6506e94a095d028c434bf4817bf97fa4626e799586bebd0aaeaaa4d5973","tubes_26in":"66622d8b8c3fb7823627c0e3e54ed6397226160d03433c568de6287f2027f751"},"focus_area":"arithmetic_verification","outcome":"shared_miss","prompt":"Compute verified 26-inch inner tubes on hand at Commuter Hub as of 2026-12-16 17:00, plus full_bins_of_12 = floor(tubes_26in / 12) and loose_tubes = tubes_26in mod 12.\nUnit conversion: 1 carton = 10 tubes.\nArithmetic rules: Apply only signed, non-VOID in-scope records dated <= 2026-12-16 17:00. A signed correction supersedes the referenced slip's quantity. Fractional returns apply to the effective quantity of the referenced slip.\nCitation rule (evidence_ids): Cite ALL signed, non-VOID records dated <= cutoff belonging to Commuter Hub 26-inch inner tubes (directly or via inherited reference to an in-scope slip), including superseded originals retained for the audit trail. Exclude other tube sizes/parts/locations, VOID slips, unsigned notes, and records dated after cutoff.\n\n[DOC-01] 2026-12-01 09:00 | Signed Hub Count #BH-1: 26-inch inner tubes = 9 cartons.\n[DOC-02] 2026-12-02 10:00 | Signed Hub Count #BH-2: 700c inner tubes = 7 cartons.\n[DOC-03] 2026-12-03 11:00 | Signed Hub Donation #DN-5: Received 4 cartons of 26-inch inner tubes.\n[DOC-04] 2026-12-04 12:00 | Signed Correction #DN-5C (re: #DN-5): Supersedes quantity; actual received = 3 cartons.\n[DOC-05] 2026-12-05 10:00 | Signed Return #DN-5R (re: #DN-5): Returned 1/5 of the effective #DN-5 quantity (pinhole defect).\n[DOC-06] 2026-12-06 14:00 | Signed Hub Swap #BS-2: Sent 4 cartons of 26-inch inner tubes to South Shop.\n[DOC-07] 2026-12-07 15:00 | Slip #BS-2-DUP | Status: VOID | Hub Swap #BS-2: Sent 4 cartons of 26-inch inner tubes.\n[DOC-08] 2026-12-08 16:00 | Signed Partial Reversal #BS-2R (re: #BS-2): South Shop returned 14 units.\n[DOC-09] 2026-12-10 10:30 | Signed Hub Intake #OT-1: Received 20 26-inch outer tires.\n[DOC-10] 2026-12-12 13:00 | Signed Write-Off #WO-3: Discarded 12 dry-rotted 26-inch inner tubes.\n[DOC-11] 2026-12-13 09:30 | Signed Correction #WO-3C (re: #WO-3): Supersedes #WO-3; actual discarded = 9 units.\n[DOC-12] 2026-12-17 09:00 | Signed Hub Delivery #DL-8: Received 2 cartons of 26-inch inner tubes.\n\nReturn ONLY a JSON object with these keys and types:\n- \"tubes_26in\": integer (tubes)\n- \"full_bins_of_12\": integer (bins)\n- \"loose_tubes\": integer (tubes)\n- \"evidence_ids\": array of strings (document IDs, order ignored)","response_fields":{"evidence_ids":"str_set","full_bins_of_12":"int","loose_tubes":"int","tubes_26in":"int"},"results":{"hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M":{"exact_pass":false,"failure_reason":"multiple_json_blocks","fields_passed":0,"fields_total":4,"missed_fields":["evidence_ids","full_bins_of_12","loose_tubes","tubes_26in"],"output_issue":"multiple_json_blocks","partial_pct":0.0},"qwen3.8:27b":{"exact_pass":false,"failure_reason":"partial","fields_passed":1,"fields_total":4,"missed_fields":["full_bins_of_12","loose_tubes","tubes_26in"],"output_issue":null,"partial_pct":25.0}},"task_id":"ex-md-08","tier":3,"title":"Bicycle co-op 26-inch inner tube inventory"},{"category":"multi_document_investigation","expected_sha256":{"cleared":"d5262f6a948baece56c6f0d8f912125417df9a90fb29f533396498cc1da92137","evidence_ids":"4bcca41bc7dde883f46cf613d2bc6c465dcd7f2762018257003dd02e7f58e3c4","last_verified_pst":"9032be0774584bc3355ef1141d8b87852f3e69cec6d8a0266f313c29675fa725","missing_proof":"bd8e92173ea191623d0431d0c7ab97d299489c86fdcd9523de8ff4adfb13d2c4"},"focus_area":"constraints","outcome":"both_solved","prompt":"Audit whether Observatory Dome 1 is cleared to open as of 2026-12-15 17:00 PST (UTC-8, so PST = UTC - 8 hours).\nClearance rule: cleared is true ONLY when BOTH a signed post-repair motor calibration AND a signed manual lock-check signoff exist for Dome 1 at or before cutoff (2026-12-15 17:00 PST).\nCitation rule (evidence_ids): Cite ALL signed, non-VOID records dated <= cutoff belonging to Dome 1 (directly or via single/multi-hop reference to an in-scope record), including cancelled dispatches and their cancellations as well as signed status notes. Exclude other domes (including records inheriting scope from another dome), VOID slips, unsigned/draft notes, informal emails, and records dated after cutoff.\n\n[DOC-01] 2026-12-12 09:00 PST | Signed Fault Log #FL-1: Dome 1 shutter jammed on north rail.\n[DOC-02] 2026-12-12 11:00 PST | Signed Fault Log #FL-2: Dome 2 shutter belt replaced and cleared.\n[DOC-03] 2026-12-12 13:00 PST | Informal email: \"Probably just frost on Dome 1.\"\n[DOC-04] 2026-12-13 08:00 PST | Signed Tech Dispatch #TD-3: Vendor visit scheduled for Dome 1.\n[DOC-05] 2026-12-13 10:00 PST | Signed Cancellation #TD-3C (re: #TD-3): Visit cancelled; no work performed.\n[DOC-06] 2026-12-14 21:00 UTC | Signed Repair Ticket #RT-8 (re: #FL-1): Roller bracket replaced.\n[DOC-07] 2026-12-14 23:15 UTC | Signed Calibration Log #CL-4 (re: #RT-8): Drive motor calibrated post-repair.\n[DOC-08] 2026-12-14 16:00 PST | Signed Lock Check #LC-9 (re: #FL-2): Manual lock check passed.\n[DOC-09] 2026-12-15 10:00 PST | Signed Duty Officer Note #DO-2: Dome 1 post-repair manual lock-check signoff not yet filed.\n[DOC-10] 2026-12-15 12:00 PST | Unsigned whiteboard note: \"Dome 1 good to go!\"\n[DOC-11] 2026-12-15 14:00 PST | Unsigned draft memo: \"Dome 1 motor still uncalibrated.\"\n[DOC-12] 2026-12-16 02:00 UTC | Signed Weather Log #WL-1: Clear skies forecast for Dome 1.\n\nReturn ONLY a JSON object with these keys and types:\n- \"cleared\": boolean\n- \"missing_proof\": string (one of none, motor_calibration, manual_lock_check, roller_repair)\n- \"last_verified_pst\": string (24-hour PST time HH:MM of the latest signed post-repair Dome 1 technical completion)\n- \"evidence_ids\": array of strings (document IDs, order ignored)","response_fields":{"cleared":"bool","evidence_ids":"str_set","last_verified_pst":"str","missing_proof":"str"},"results":{"hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M":{"exact_pass":true,"failure_reason":"ok","fields_passed":4,"fields_total":4,"missed_fields":[],"output_issue":null,"partial_pct":100.0},"qwen3.8:27b":{"exact_pass":true,"failure_reason":"ok","fields_passed":4,"fields_total":4,"missed_fields":[],"output_issue":null,"partial_pct":100.0}},"task_id":"ex-md-09","tier":3,"title":"Observatory Dome 1 shutter clearance audit"},{"category":"multi_document_investigation","expected_sha256":{"evidence_ids":"cb93354f97779238e35acad3e6fb97d84be277dffc93c7c1b9f67ab2e5e82d1e","overflow_reams_above_250":"9ddadfe0203d89470fc7be23ae9c4f54a030231dab5ef4b0e773e9c37d1f2763","unverified_disposal_pending":"4026e0ec651f149cd7e4c2133c1e3af3377ac83debaf6af139fdb09b031f95bb","verified_reams_80g":"b538b64d32e9d8e765ff38d8790e6446734eef7ce14acaab90bf8fc425e50cca"},"focus_area":"arithmetic_verification","outcome":"split","prompt":"Audit verified Ream-80g paper stock on hand at Main Shop for fiscal window 2026-10-01 through 2026-12-15 inclusive, and overflow_reams_above_250 = max(0, verified_reams_80g - 250) above the 250-ream shelf capacity.\nUnit conversion: 1 skid = 40 reams; 1 case = 5 reams.\nArithmetic rules: Apply only signed, non-VOID in-scope records dated within 2026-10-01..2026-12-15. When multiple signed addenda supersede the same purchase, only the latest signed addendum governs. Percentage returns apply to the effective quantity of the referenced purchase. Items awaiting a signed disposal slip are NOT deducted from verified stock; set unverified_disposal_pending to true if any signed in-window in-scope record reports a pending unexecuted disposal.\nCitation rule (evidence_ids): Cite ALL signed, non-VOID records dated within the window belonging to Main Shop Ream-80g (directly or via single/multi-hop reference to an in-scope slip), including superseded originals/addenda, reversed transfers and their reversals, and signed pending-disposal notes (audit trail, even when net arithmetic impact is zero or replaced). Exclude other paper weights/branches, VOID slips, unsigned notes, and out-of-window records.\n\n[DOC-01] 2026-10-01 | Signed Main Shop Audit #PA-1: Opening Ream-80g = 5 skids.\n[DOC-02] 2026-10-08 | Signed West Annex Audit #WA-1: Ream-80g = 110 reams.\n[DOC-03] 2026-10-15 | Signed Purchase #PO-11 (Main Shop): Received 24 cases Ream-80g.\n[DOC-04] 2026-10-20 | Signed Purchase #PO-12 (Main Shop): Received 16 cases Ream-100g.\n[DOC-05] 2026-10-28 | Signed Addendum #PO-11C (re: #PO-11): Supersedes quantity; actual received = 22 cases.\n[DOC-06] 2026-11-02 | Signed Addendum #PO-11D (re: #PO-11C): Supersedes #PO-11C; final verified delivery = 20 cases.\n[DOC-07] 2026-11-06 | Signed Return #PO-11R (re: #PO-11): Returned 15% of the effective #PO-11 quantity (torn wrap).\n[DOC-08] 2026-11-10 | Signed Transfer #TR-7 (Main Shop): Sent 10 cases Ream-80g to Event Desk.\n[DOC-09] 2026-11-14 | Signed Reversal #TR-7R (re: #TR-7): Full cancellation; entire transfer returned.\n[DOC-10] 2026-11-22 | Signed Write-Off #SP-3 (Main Shop): Removed 18 water-spotted reams Ream-80g.\n[DOC-11] 2026-12-08 | Signed Manager Note #MN-6 (Main Shop): 15 damaged Ream-80g reams await signed disposal slip.\n[DOC-12] 2026-12-18 | Signed Purchase #PO-19 (Main Shop): Received 12 cases Ream-80g.\n\nReturn ONLY a JSON object with these keys and types:\n- \"verified_reams_80g\": integer (reams)\n- \"unverified_disposal_pending\": boolean\n- \"overflow_reams_above_250\": integer (reams, 0 if at or below 250)\n- \"evidence_ids\": array of strings (document IDs, order ignored)","response_fields":{"evidence_ids":"str_set","overflow_reams_above_250":"int","unverified_disposal_pending":"bool","verified_reams_80g":"int"},"results":{"hf.co/unsloth/Qwen4-35B-A3B-GGUF:UD-Q4_K_M":{"exact_pass":false,"failure_reason":"multiple_json_blocks","fields_passed":0,"fields_total":4,"missed_fields":["evidence_ids","overflow_reams_above_250","unverified_disposal_pending","verified_reams_80g"],"output_issue":"multiple_json_blocks","partial_pct":0.0},"qwen3.8:27b":{"exact_pass":true,"failure_reason":"ok","fields_passed":4,"fields_total":4,"missed_fields":[],"output_issue":null,"partial_pct":100.0}},"task_id":"ex-md-10","tier":3,"title":"Print-shop quarterly Ream-80g paper audit"}],"tasks_sha256":"537aff743611a59da8a6d37a574dbeb1ccb4605bd0e1b77c1e3ea72172bfa900","version":"argos-harder-extension/1.0.0"};
/* HARDER_PRACTICE_DATA_END */

// Compact pure-JS SHA-256 (FIPS 180-4) so manual practice scoring works offline on any origin.
const HP_SHA256_K = [
  0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
  0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
  0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
  0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
  0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
  0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
  0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
  0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2,
];
function hpSha256Hex(str) {
  const bytes = new TextEncoder().encode(str);
  const bitLen = bytes.length * 8;
  const paddedLen = Math.ceil((bytes.length + 9) / 64) * 64;
  const buf = new Uint8Array(paddedLen);
  buf.set(bytes);
  buf[bytes.length] = 0x80;
  const dv = new DataView(buf.buffer);
  dv.setUint32(paddedLen - 8, Math.floor(bitLen / 0x100000000), false);
  dv.setUint32(paddedLen - 4, bitLen >>> 0, false);
  let h0 = 0x6a09e667, h1 = 0xbb67ae85, h2 = 0x3c6ef372, h3 = 0xa54ff53a;
  let h4 = 0x510e527f, h5 = 0x9b05688c, h6 = 0x1f83d9ab, h7 = 0x5be0cd19;
  const w = new Uint32Array(64);
  const rotr = (x, n) => (x >>> n) | (x << (32 - n));
  for (let i = 0; i < paddedLen; i += 64) {
    for (let j = 0; j < 16; j++) w[j] = dv.getUint32(i + j * 4, false);
    for (let j = 16; j < 64; j++) {
      const s0 = rotr(w[j - 15], 7) ^ rotr(w[j - 15], 18) ^ (w[j - 15] >>> 3);
      const s1 = rotr(w[j - 2], 17) ^ rotr(w[j - 2], 19) ^ (w[j - 2] >>> 10);
      w[j] = (w[j - 16] + s0 + w[j - 7] + s1) >>> 0;
    }
    let a = h0, b = h1, c = h2, d = h3, e = h4, f = h5, g = h6, h = h7;
    for (let j = 0; j < 64; j++) {
      const S1 = rotr(e, 6) ^ rotr(e, 11) ^ rotr(e, 25);
      const ch = (e & f) ^ (~e & g);
      const temp1 = (h + S1 + ch + HP_SHA256_K[j] + w[j]) >>> 0;
      const S0 = rotr(a, 2) ^ rotr(a, 13) ^ rotr(a, 22);
      const maj = (a & b) ^ (a & c) ^ (b & c);
      const temp2 = (S0 + maj) >>> 0;
      h = g; g = f; f = e; e = (d + temp1) >>> 0;
      d = c; c = b; b = a; a = (temp1 + temp2) >>> 0;
    }
    h0 = (h0 + a) >>> 0; h1 = (h1 + b) >>> 0; h2 = (h2 + c) >>> 0; h3 = (h3 + d) >>> 0;
    h4 = (h4 + e) >>> 0; h5 = (h5 + f) >>> 0; h6 = (h6 + g) >>> 0; h7 = (h7 + h) >>> 0;
  }
  return [h0, h1, h2, h3, h4, h5, h6, h7].map(n => n.toString(16).padStart(8, '0')).join('');
}

const HP_FLOAT = Symbol('hpFloat');
const HP_INT_RAW = Symbol('hpIntRaw');

// Reject duplicate keys at any object nesting level to match verify.py's _no_dup_pairs_hook,
// and preserve JSON float/exponent lexemes (e.g. 2.0, 2e0, -0.0) so int scoring matches Python.
function hpParseJsonNoDupKeys(text) {
  let pos = 0;
  const len = text.length;
  const skipWs = () => { while (pos < len && /\s/.test(text[pos])) pos++; };
  function parseString() {
    const start = pos;
    if (text[pos] !== '"') throw new Error('Expected string');
    pos++;
    while (pos < len) {
      const ch = text[pos++];
      if (ch === '\\') {
        if (pos >= len) throw new Error('Unterminated escape');
        if (text[pos] === 'u') {
          if (pos + 5 > len) throw new Error('Unterminated unicode escape');
          pos += 5;
        } else {
          pos += 1;
        }
      } else if (ch === '"') {
        return JSON.parse(text.slice(start, pos));
      }
    }
    throw new Error('Unterminated string');
  }
  function parseValue() {
    skipWs();
    if (pos >= len) throw new Error('Unexpected end');
    const ch = text[pos];
    if (ch === '{') {
      pos++;
      skipWs();
      const obj = Object.create(null);
      const seen = new Set();
      if (text[pos] === '}') { pos++; return obj; }
      while (pos < len) {
        skipWs();
        const key = parseString();
        if (seen.has(key)) throw new Error('Duplicate key: ' + key);
        seen.add(key);
        skipWs();
        if (text[pos++] !== ':') throw new Error('Expected colon');
        obj[key] = parseValue();
        skipWs();
        const sep = text[pos++];
        if (sep === '}') return obj;
        if (sep !== ',') throw new Error('Expected comma or brace');
      }
      throw new Error('Unterminated object');
    }
    if (ch === '[') {
      pos++;
      skipWs();
      const arr = [];
      if (text[pos] === ']') { pos++; return arr; }
      while (pos < len) {
        arr.push(parseValue());
        skipWs();
        const sep = text[pos++];
        if (sep === ']') return arr;
        if (sep !== ',') throw new Error('Expected comma or bracket');
      }
      throw new Error('Unterminated array');
    }
    if (ch === '"') return parseString();
    if (text.startsWith('true', pos)) { pos += 4; return true; }
    if (text.startsWith('false', pos)) { pos += 5; return false; }
    if (text.startsWith('null', pos)) { pos += 4; return null; }
    const m = /^-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?/.exec(text.slice(pos));
    if (m) {
      const lex = m[0];
      pos += lex.length;
      if (/[.eE]/.test(lex)) return Object.freeze({[HP_FLOAT]: Number(lex)});
      const n = Number(lex);
      if (Number.isSafeInteger(n)) return Object.is(n, -0) ? 0 : n;
      return Object.freeze({[HP_INT_RAW]: lex === '-0' ? '0' : lex});
    }
    throw new Error('Invalid JSON token');
  }
  const value = parseValue();
  skipWs();
  if (pos !== len) throw new Error('Trailing content');
  return value;
}

const HP_FENCE_RE = /```(?:json)?\s*(\{[\s\S]*?\})\s*```/gi;
function hpExtractJsonObject(content) {
  if (typeof content !== 'string' || !content.trim()) return {parsed: null, status: 'empty_response'};
  const text = content.trim();
  const candidates = [text];
  const fenced = [];
  HP_FENCE_RE.lastIndex = 0;
  let match;
  while ((match = HP_FENCE_RE.exec(text)) !== null) fenced.push(match[1].trim());
  if (fenced.length === 1) candidates.unshift(fenced[0]);
  else if (fenced.length > 1) return {parsed: null, status: 'multiple_json_blocks'};
  for (const cand of candidates) {
    let val;
    try { val = hpParseJsonNoDupKeys(cand); } catch { continue; }
    if (val && typeof val === 'object' && !Array.isArray(val)) return {parsed: val, status: 'ok'};
    return {parsed: null, status: 'json_not_object'};
  }
  return {parsed: null, status: 'invalid_json'};
}

const HP_TYPE_LABELS = {
  int: 'integer',
  bool: 'boolean',
  str: 'string',
  str_set: 'string array (unique items, order ignored)',
};
const HP_ISSUE_LABELS = {
  token_limit: 'Token limit reached (invalid JSON)',
  multiple_json_blocks: 'Multiple JSON blocks',
  invalid_json: 'Invalid JSON',
  empty_response: 'Empty response',
  json_not_object: 'JSON is not an object',
  missing_json: 'Missing JSON object',
  not_scored: 'Not scored',
};
const HP_OUTCOME_LABELS = {
  shared_miss: 'Shared miss',
  split: 'Split',
  both_solved: 'Both solved',
};
function hpNormalizeToken(fieldType, got) {
  if (fieldType === 'int') {
    if (got && typeof got === 'object' && Object.prototype.hasOwnProperty.call(got, HP_INT_RAW)) {
      return {ok: true, token: 'int:' + got[HP_INT_RAW]};
    }
    if (typeof got !== 'number' || !Number.isSafeInteger(got)) return {ok: false, reason: 'wrong_type'};
    return {ok: true, token: 'int:' + (Object.is(got, -0) ? 0 : got)};
  }
  if (fieldType === 'bool') {
    if (typeof got !== 'boolean') return {ok: false, reason: 'wrong_type'};
    return {ok: true, token: got ? 'bool:true' : 'bool:false'};
  }
  if (fieldType === 'str') {
    if (typeof got !== 'string') return {ok: false, reason: 'wrong_type'};
    return {ok: true, token: 'str:' + got.trim()};
  }
  if (fieldType === 'str_set') {
    if (!Array.isArray(got) || !got.every(x => typeof x === 'string')) return {ok: false, reason: 'wrong_type'};
    const trimmed = got.map(x => x.trim());
    const uniq = Array.from(new Set(trimmed)).sort();
    if (uniq.length !== trimmed.length) return {ok: false, reason: 'duplicate_item'};
    return {ok: true, token: 'str_set:' + JSON.stringify(uniq)};
  }
  return {ok: false, reason: 'wrong_type'};
}

function hpScoreResponse(task, content) {
  const {parsed, status} = hpExtractJsonObject(content);
  const fields = Object.keys(task.response_fields);
  if (!parsed) {
    return {
      parse_status: status,
      exact_pass: false,
      fields_passed: 0,
      fields_total: fields.length,
      results: fields.map(key => ({key, passed: false, reason: status})),
    };
  }
  let passed = 0;
  const results = fields.map(key => {
    if (!(key in parsed)) return {key, passed: false, reason: 'missing'};
    const norm = hpNormalizeToken(task.response_fields[key], parsed[key]);
    if (!norm.ok) return {key, passed: false, reason: norm.reason};
    const ok = hpSha256Hex(norm.token) === task.expected_sha256[key];
    if (ok) passed++;
    return {key, passed: ok, reason: ok ? 'ok' : 'mismatch'};
  });
  return {
    parse_status: 'ok',
    exact_pass: passed === fields.length,
    fields_passed: passed,
    fields_total: fields.length,
    results,
  };
}

function hpTestsUrl(params) {
  const watchOnly = document.body.hasAttribute('data-watch-only');
  const token = new URLSearchParams(location.search).get('token') || '';
  const url = new URL('/tests', location.origin);
  if (!watchOnly && token) url.searchParams.set('token', token);
  for (const [k, v] of Object.entries(params || {})) {
    if (v && v !== 'all') url.searchParams.set(k, v);
  }
  return url.pathname + url.search + '#harder-practice';
}

function hpSummarizeOutcomeCounts(tasks) {
  let shared = 0, split = 0, solved = 0;
  for (const t of tasks) {
    if (t.outcome === 'shared_miss') shared++;
    else if (t.outcome === 'split') split++;
    else if (t.outcome === 'both_solved') solved++;
  }
  return {total: tasks.length, shared, split, solved};
}

function hpFeedbackLabel(reason) {
  return ({
    ok: 'Correct',
    missing: 'Missing key',
    mismatch: 'Wrong value',
    wrong_type: 'Wrong type',
    duplicate_item: 'Duplicate item in list',
    empty_response: 'Empty response',
    multiple_json_blocks: 'Multiple JSON blocks found',
    json_not_object: 'Expected a JSON object',
    invalid_json: 'Invalid JSON or duplicate keys',
  })[reason] || reason;
}

function hpModelChip(res) {
  if (res.output_issue) {
    const label = res.output_issue === 'token_limit' ? 'Token limit' :
      res.output_issue === 'multiple_json_blocks' ? 'Multi JSON' : 'Format error';
    return {kind: 'issue', text: label};
  }
  if (res.exact_pass) return {kind: 'pass', text: res.fields_passed + '/' + res.fields_total};
  if (res.fields_passed > 0) return {kind: 'partial', text: res.fields_passed + '/' + res.fields_total};
  return {kind: 'miss', text: '0/' + res.fields_total};
}

function initHarderPractice() {
  const root = byId('harder-practice');
  const hp = HARDER_PRACTICE_DATA;
  if (!root || !hp || !Array.isArray(hp.tasks) || !Array.isArray(hp.models)) return;

  const catLabel = Object.fromEntries(hp.categories.map(c => [c.id, c.label]));
  const focusLabel = Object.fromEntries(hp.focus_areas.map(f => [f.id, f.label]));
  const outcomeCounts = hpSummarizeOutcomeCounts(hp.tasks);
  const query = new URLSearchParams(location.search);

  const validFilters = new Set(['all', 'shared', 'split', 'solved']);
  const validCats = new Set(['all', ...hp.categories.map(c => c.id)]);
  const validFocus = new Set(['all', ...hp.focus_areas.map(f => f.id)]);
  const taskIds = new Set(hp.tasks.map(t => t.task_id));

  const state = {
    filter: validFilters.has(query.get('hpFilter')) ? query.get('hpFilter') : 'all',
    category: validCats.has(query.get('hpCategory')) ? query.get('hpCategory') : 'all',
    focus: validFocus.has(query.get('hpFocus')) ? query.get('hpFocus') : 'all',
    selectedId: taskIds.has(query.get('hpTask')) ? query.get('hpTask') : '',
    retryOpen: new Set(),
    drafts: Object.create(null),
    scores: Object.create(null),
    copyStatus: Object.create(null),
  };

  function filteredTasks() {
    return hp.tasks.filter(t => {
      if (state.filter === 'shared' && t.outcome !== 'shared_miss') return false;
      if (state.filter === 'split' && t.outcome !== 'split') return false;
      if (state.filter === 'solved' && t.outcome !== 'both_solved') return false;
      if (state.category !== 'all' && t.category !== state.category) return false;
      if (state.focus !== 'all' && t.focus_area !== state.focus) return false;
      return true;
    });
  }

  function ensureSelection(list) {
    if (list.some(t => t.task_id === state.selectedId)) return;
    state.selectedId = list.length ? list[0].task_id : '';
  }

  // Populate the one-sentence answer at the top of Test results from saved practice scores.
  const answerEl = byId('tests-answer');
  if (answerEl && hp.models.length >= 2) {
    const sorted = [...hp.models].sort((a, b) => b.overall.exact_passed - a.overall.exact_passed);
    const first = sorted[0], second = sorted[1];
    if (first.overall.exact_passed === second.overall.exact_passed) {
      answerEl.textContent = 'On the harder practice set, ' + first.label + ' and ' + second.label +
        ' tied with ' + first.overall.exact_passed + ' of ' + first.overall.total_tasks + ' right each (' +
        outcomeCounts.shared + ' both missed, ' + outcomeCounts.split + ' split, ' + outcomeCounts.solved + ' both solved).';
    } else {
      answerEl.textContent = 'On the harder practice set, ' + first.label + ' got ' + first.overall.exact_passed +
        ' of ' + first.overall.total_tasks + ' right and ' + second.label + ' got ' + second.overall.exact_passed +
        ' of ' + second.overall.total_tasks + ' right.';
    }
  }

  // Static header, one-line caveat, outcome strip, category table, and collapsed Run details (immune to 5s polling).
  const head = add(root, 'div', '', 'hp-head');
  const titleWrap = add(head, 'div');
  add(titleWrap, 'p', 'Public practice · ' + hp.models.length + ' models', 'hp-kicker');
  const heading = add(titleWrap, 'h2', 'Harder practice');
  heading.id = 'hp-title';

  add(root, 'p',
    'Each model answered once. Use these results to choose what to practice.',
    'hp-caveat');

  const strip = add(root, 'div', '', 'hp-outcome-strip');
  for (const [labelText, val, tone] of [
    ['Questions', outcomeCounts.total, 'total'],
    ['Both missed', outcomeCounts.shared, 'shared'],
    ['Split', outcomeCounts.split, 'split'],
    ['Both solved', outcomeCounts.solved, 'solved'],
  ]) {
    const card = add(strip, 'div', '', 'hp-stat');
    card.dataset.tone = tone;
    add(card, 'span', labelText);
    add(card, 'strong', String(val));
  }

  const cmpWrap = add(root, 'div', '', 'hp-compare-wrap');
  const table = add(cmpWrap, 'table', '', 'hp-compare-table');
  const thead = add(table, 'thead');
  const hrow = add(thead, 'tr');
  add(hrow, 'th', 'Category');
  for (const m of hp.models) add(hrow, 'th', m.label + ' (exact · partial)');
  const tbody = add(table, 'tbody');
  function appendScoreRow(rowLabel, getter) {
    const tr = add(tbody, 'tr');
    const th = add(tr, 'th', rowLabel);
    th.scope = 'row';
    hp.models.forEach((m, mi) => {
      const b = getter(m);
      const td = add(tr, 'td');
      td.dataset.modelLabel = m.label;
      const cell = add(td, 'div', '', 'hp-score-cell');
      const line = add(cell, 'div', '', 'hp-score-line');
      add(line, 'strong', b.exact_passed + '/' + b.total_tasks);
      add(line, 'span', b.mean_partial_pct.toFixed(1) + '% partial');
      const bar = add(cell, 'div', '', 'hp-mini-bar');
      bar.dataset.model = String(mi);
      bar.setAttribute('role', 'img');
      bar.setAttribute('aria-label', m.short_label + ' ' + rowLabel + ': ' + b.exact_passed + ' of ' + b.total_tasks + ' exact, ' + b.mean_partial_pct.toFixed(1) + '% mean partial');
      const fill = add(bar, 'span');
      fill.style.width = (b.total_tasks ? Math.round(100 * b.exact_passed / b.total_tasks) : 0) + '%';
    });
  }
  for (const cat of hp.categories) appendScoreRow(cat.label, m => m.by_category[cat.id]);
  appendScoreRow('All categories', m => m.overall);

  const issueParts = hp.models.map(m => {
    const o = m.overall;
    const bits = [];
    if (o.token_limits) bits.push(o.token_limits + ' hit answer limit');
    if (o.multi_json_blocks) bits.push(o.multi_json_blocks + ' returned multiple JSON blocks');
    const other = o.output_issues - o.token_limits - o.multi_json_blocks;
    if (other > 0) bits.push(other + ' other format error');
    return m.short_label + ': ' + (bits.length ? bits.join(', ') : 'none');
  });
  const runDetails = add(root, 'details', '', 'hp-run-details');
  add(runDetails, 'summary', 'Run details and settings');
  const dl = add(runDetails, 'dl', '', 'hp-run-dl');
  for (const [k, v] of [
    ['Test set', hp.version + ' (' + hp.partition + ')'],
    ['Settings', hp.settings.num_predict.toLocaleString() + '-token answer limit · context ' + hp.settings.num_ctx.toLocaleString() + ' · temperature ' + hp.settings.temperature + ' · seed ' + hp.settings.seed + ' · no tools'],
    ['Check ID', hp.settings_signature + ' · questions ' + hp.tasks_sha256.slice(0, 12)],
    ['Output issues', issueParts.join(' · ') + ' (0 field credit, no retries)'],
  ]) {
    const row = add(dl, 'div');
    add(row, 'dt', k);
    add(row, 'dd', v);
  }

  // Interactive filter bar.
  const controls = add(root, 'div', '', 'hp-controls');
  const pillGroup = add(controls, 'div', '', 'hp-filter-pills');
  pillGroup.setAttribute('role', 'group');
  pillGroup.setAttribute('aria-label', 'Filter questions by outcome');
  const pillButtons = {};
  for (const [id, text] of [
    ['all', 'All (' + outcomeCounts.total + ')'],
    ['shared', 'Both missed (' + outcomeCounts.shared + ')'],
    ['split', 'Split (' + outcomeCounts.split + ')'],
    ['solved', 'Both solved (' + outcomeCounts.solved + ')'],
  ]) {
    const btn = add(pillGroup, 'button', text, 'hp-pill');
    btn.type = 'button';
    btn.dataset.filter = id;
    btn.onclick = () => {
      state.filter = id;
      renderExplorer();
      pillButtons[id].focus({preventScroll: true});
    };
    pillButtons[id] = btn;
  }

  const selects = add(controls, 'div', '', 'hp-selects');
  const catSelect = add(selects, 'select', '', 'hp-select');
  catSelect.setAttribute('aria-label', 'Filter by category');
  add(catSelect, 'option', 'All categories').value = 'all';
  for (const c of hp.categories) add(catSelect, 'option', c.label).value = c.id;
  catSelect.onchange = () => { state.category = catSelect.value; renderExplorer(); };

  const focusSelect = add(selects, 'select', '', 'hp-select');
  focusSelect.setAttribute('aria-label', 'Filter by review focus');
  add(focusSelect, 'option', 'All focus areas').value = 'all';
  for (const f of hp.focus_areas) add(focusSelect, 'option', f.label).value = f.id;
  focusSelect.onchange = () => { state.focus = focusSelect.value; renderExplorer(); };

  const resetBtn = add(selects, 'button', 'Reset', 'hp-reset-btn');
  resetBtn.type = 'button';
  resetBtn.onclick = () => {
    state.filter = 'all';
    state.category = 'all';
    state.focus = 'all';
    renderExplorer();
  };

  const listMeta = add(root, 'p', '', 'hp-list-meta');
  listMeta.setAttribute('role', 'status');
  const grid = add(root, 'div', '', 'hp-grid');
  const listWrap = add(grid, 'div', '', 'hp-task-list');
  listWrap.setAttribute('aria-label', 'Practice questions');
  const drillWrap = add(grid, 'div', '', 'hp-drill');
  drillWrap.setAttribute('aria-label', 'Question details and manual practice');

  function renderDrill(task) {
    drillWrap.replaceChildren();
    if (!task) {
      add(drillWrap, 'p', 'No questions match the current filters. Choose Reset to show all practice questions.', 'hp-empty');
      return;
    }
    const dhead = add(drillWrap, 'div', '', 'hp-drill-head');
    const titleBox = add(dhead, 'div');
    add(titleBox, 'p', 'Level ' + task.tier + ' · ' + task.task_id, 'hp-kicker');
    add(titleBox, 'h3', task.title);

    const badges = add(drillWrap, 'div', '', 'hp-drill-badges');
    const outTag = add(badges, 'span', HP_OUTCOME_LABELS[task.outcome] || task.outcome, 'hp-tag');
    outTag.dataset.outcome = task.outcome;
    add(badges, 'span', catLabel[task.category] || task.category, 'hp-tag');
    add(badges, 'span', focusLabel[task.focus_area] || task.focus_area, 'hp-tag');

    const mcards = add(drillWrap, 'div', '', 'hp-model-cards');
    for (const m of hp.models) {
      const r = task.results[m.id];
      const mc = add(mcards, 'div', '', 'hp-model-card');
      const top = add(mc, 'div', '', 'hp-model-card-top');
      add(top, 'strong', m.label);
      const chip = hpModelChip(r);
      add(top, 'span',
        r.exact_pass ? 'Full credit (' + r.fields_passed + '/' + r.fields_total + ')' :
          chip.kind === 'issue' ? '0/' + r.fields_total + ' · Output issue' :
            r.fields_passed + '/' + r.fields_total + ' (' + r.partial_pct.toFixed(1) + '%)',
        'hp-chip').dataset.kind = chip.kind;
      if (r.output_issue) {
        add(mc, 'p', 'Output issue: ' + (HP_ISSUE_LABELS[r.output_issue] || r.output_issue) + '. Responses that cannot be scored get 0 credit; missed fields are listed below.', 'hp-model-detail');
      } else if (r.exact_pass) {
        add(mc, 'p', 'All ' + r.fields_total + ' fields matched the answer key.', 'hp-model-detail');
      } else {
        add(mc, 'p', 'Missed ' + r.missed_fields.length + ' of ' + r.fields_total + ' field' + (r.missed_fields.length === 1 ? '' : 's') + ':', 'hp-model-detail');
      }
      if (r.missed_fields.length) {
        const ml = add(mc, 'div', '', 'hp-missed-list');
        for (const f of r.missed_fields) add(ml, 'code', f);
      }
    }

    // Manual practice retry section (completely offline, no persistence, separate from model scores).
    const retry = add(drillWrap, 'details', '', 'hp-retry-box');
    retry.open = state.retryOpen.has(task.task_id);
    retry.ontoggle = () => {
      if (retry.open) state.retryOpen.add(task.task_id);
      else state.retryOpen.delete(task.task_id);
    };
    add(retry, 'summary', 'Retry this public question (manual practice)');
    add(retry, 'p', 'Manual practice only · scored locally in this browser with no network calls or saved state. Does not change calibration scores or Auto Climb.', 'hp-retry-note');

    const promptPre = add(retry, 'pre', task.prompt, 'hp-prompt-pre');
    promptPre.tabIndex = 0;
    promptPre.setAttribute('aria-label', 'Public question prompt for ' + task.task_id);

    const copyRow = add(retry, 'div', '', 'hp-retry-actions');
    const copyBtn = add(copyRow, 'button', 'Copy prompt', 'hp-btn');
    copyBtn.type = 'button';
    const copyStatus = add(copyRow, 'span', state.copyStatus[task.task_id] || '', 'hp-copy-status');
    copyStatus.setAttribute('role', 'status');
    copyBtn.onclick = async () => {
      let ok = false;
      try {
        if (navigator.clipboard?.writeText) {
          await navigator.clipboard.writeText(task.prompt);
          ok = true;
        }
      } catch {}
      if (!ok) {
        try {
          const tmp = document.createElement('textarea');
          tmp.value = task.prompt;
          tmp.setAttribute('readonly', '');
          document.body.append(tmp);
          tmp.select();
          ok = document.execCommand('copy');
          tmp.remove();
        } catch {}
      }
      state.copyStatus[task.task_id] = ok ? 'Prompt copied' : 'Select prompt text to copy';
      copyStatus.textContent = state.copyStatus[task.task_id];
    };

    const keys = Object.keys(task.response_fields);
    add(retry, 'p',
      'Expected JSON keys: ' + keys.map(k => k + ' (' + (HP_TYPE_LABELS[task.response_fields[k]] || task.response_fields[k]) + ')').join(', ') + '.',
      'hp-schema-hint');

    const taId = 'hp-retry-input-' + task.task_id;
    const lbl = add(retry, 'label', 'Paste JSON response', 'hp-retry-label');
    lbl.htmlFor = taId;
    const ta = add(retry, 'textarea', '', 'hp-textarea');
    ta.id = taId;
    ta.spellcheck = false;
    ta.placeholder = 'Paste a single JSON object with the required keys…';
    ta.value = state.drafts[task.task_id] || '';
    ta.oninput = () => { state.drafts[task.task_id] = ta.value; };

    const scoreRow = add(retry, 'div', '', 'hp-retry-actions');
    const scoreBtn = add(scoreRow, 'button', 'Score locally', 'hp-btn hp-btn-primary');
    scoreBtn.type = 'button';
    const clearBtn = add(scoreRow, 'button', 'Clear', 'hp-btn');
    clearBtn.type = 'button';

    const fbMount = add(retry, 'div');
    function renderFeedback() {
      fbMount.replaceChildren();
      const sc = state.scores[task.task_id];
      if (!sc) return;
      const box = add(fbMount, 'div', '', 'hp-feedback');
      box.setAttribute('role', 'status');
      box.dataset.state = sc.exact_pass ? 'pass' : sc.fields_passed > 0 ? 'partial' : 'fail';
      const headLine = sc.parse_status !== 'ok'
        ? 'Could not score JSON: ' + hpFeedbackLabel(sc.parse_status) + ' (0/' + sc.fields_total + ' fields).'
        : sc.exact_pass
          ? 'Manual check: full credit (' + sc.fields_passed + '/' + sc.fields_total + ' fields matched).'
          : 'Manual check: ' + sc.fields_passed + '/' + sc.fields_total + ' fields matched.';
      add(box, 'strong', headLine);
      const ul = add(box, 'ul', '', 'hp-feedback-list');
      for (const fr of sc.results) {
        const li = add(ul, 'li');
        add(li, 'code', fr.key);
        add(li, 'span', hpFeedbackLabel(fr.reason), 'hp-chip').dataset.kind = fr.passed ? 'pass' : 'miss';
      }
    }
    scoreBtn.onclick = () => {
      state.drafts[task.task_id] = ta.value;
      state.scores[task.task_id] = hpScoreResponse(task, ta.value);
      renderFeedback();
    };
    clearBtn.onclick = () => {
      ta.value = '';
      state.drafts[task.task_id] = '';
      delete state.scores[task.task_id];
      renderFeedback();
      ta.focus({preventScroll: true});
    };
    renderFeedback();
  }

  function renderExplorer() {
    for (const [id, btn] of Object.entries(pillButtons)) {
      btn.setAttribute('aria-pressed', String(state.filter === id));
    }
    catSelect.value = state.category;
    focusSelect.value = state.focus;
    resetBtn.hidden = state.filter === 'all' && state.category === 'all' && state.focus === 'all';

    const list = filteredTasks();
    ensureSelection(list);
    listMeta.textContent = 'Showing ' + list.length + ' of ' + outcomeCounts.total + ' practice questions. Select a question to see field details or try it yourself.';

    const prevScroll = listWrap.scrollTop;
    listWrap.replaceChildren();
    if (!list.length) {
      add(listWrap, 'p', 'No questions match these filters.', 'hp-empty');
      renderDrill(null);
      return;
    }
    for (const task of list) {
      const btn = add(listWrap, 'button', '', 'hp-task-row');
      btn.type = 'button';
      btn.dataset.taskId = task.task_id;
      btn.setAttribute('aria-pressed', String(task.task_id === state.selectedId));
      const left = add(btn, 'span');
      add(left, 'span', task.title, 'hp-row-title');
      add(left, 'span', 'Level ' + task.tier + ' · ' + (catLabel[task.category] || task.category) + ' · ' + task.task_id, 'hp-row-sub');
      const chips = add(btn, 'span', '', 'hp-row-chips');
      for (const m of hp.models) {
        const c = hpModelChip(task.results[m.id]);
        const chipEl = add(chips, 'span', m.short_label + ' ' + c.text, 'hp-chip');
        chipEl.dataset.kind = c.kind;
      }
      btn.onclick = () => {
        state.selectedId = task.task_id;
        listWrap.querySelectorAll('.hp-task-row').forEach(r => r.setAttribute('aria-pressed', String(r.dataset.taskId === state.selectedId)));
        renderDrill(task);
      };
    }
    listWrap.scrollTop = prevScroll;
    renderDrill(list.find(t => t.task_id === state.selectedId) || null);
  }

  renderExplorer();
}

function initHarderClimbFocus() {
  const mount = byId('hp-climb-focus');
  const hp = HARDER_PRACTICE_DATA;
  if (!mount || !hp || !Array.isArray(hp.tasks) || !Array.isArray(hp.models)) return;

  const counts = hpSummarizeOutcomeCounts(hp.tasks);
  const sharedTasks = hp.tasks.filter(t => t.outcome === 'shared_miss');
  const focusGroups = hp.focus_areas
    .map(f => ({
      ...f,
      tasks: sharedTasks.filter(t => t.focus_area === f.id),
    }))
    .filter(g => g.tasks.length > 0)
    .sort((a, b) => b.tasks.length - a.tasks.length);

  // Preserve any existing <link>/<script> elements by only removing rendered UI children.
  mount.querySelectorAll('.hp-climb-body').forEach(el => el.remove());
  const body = add(mount, 'div', '', 'hp-climb-body');

  const head = add(body, 'div', '', 'hp-climb-head');
  const left = add(head, 'div');
  add(left, 'p', 'Harder practice · targeted review', 'hp-climb-kicker');
  const heading = add(left, 'h5', 'Practice focus from shared misses');
  heading.id = 'hp-climb-title';
  add(head, 'span', 'Practice only', 'hp-climb-pill');

  const modelSummary = hp.models.map(m =>
    m.short_label + ' ' + m.overall.exact_passed + '/' + m.overall.total_tasks +
    ' (' + m.overall.mean_partial_pct.toFixed(1) + '% partial)'
  ).join(' · ');
  add(body, 'p',
    'Both models missed ' + counts.shared + ' of ' + counts.total + ' questions (split ' +
    counts.split + ', both solved ' + counts.solved + '). Latest snapshot: ' + modelSummary + '.',
    'hp-climb-summary');

  const queue = add(body, 'div', '', 'hp-climb-queue');
  for (const group of focusGroups) {
    const card = add(queue, 'div', '', 'hp-climb-card');
    const cHead = add(card, 'div', '', 'hp-climb-card-head');
    add(cHead, 'strong', group.label);
    add(cHead, 'span', group.tasks.length + ' shared', 'hp-climb-count');
    add(card, 'p', group.action);
    const idRow = add(card, 'div', '', 'hp-climb-ids');
    for (const t of group.tasks) {
      const idLink = add(idRow, 'a', t.task_id.toUpperCase(), 'hp-climb-id-link');
      idLink.href = hpTestsUrl({hpFilter: 'shared', hpFocus: group.id, hpTask: t.task_id});
      idLink.title = 'Inspect ' + t.task_id + ': ' + t.title;
    }
    const cta = add(card, 'a', 'Review ' + group.label.toLowerCase() + ' →', 'hp-climb-card-cta');
    cta.href = hpTestsUrl({hpFilter: 'shared', hpFocus: group.id});
  }

  const actions = add(body, 'div', '', 'hp-climb-actions');
  const sharedCta = add(actions, 'a', 'Review all shared misses (' + counts.shared + ') →', 'hp-climb-btn hp-climb-btn-primary');
  sharedCta.href = hpTestsUrl({hpFilter: 'shared'});
  const fullCta = add(actions, 'a', 'Open full comparison →', 'hp-climb-btn');
  fullCta.href = hpTestsUrl({});

  // Opt-in autonomous harder practice launcher (never auto-starts; separate from manual practice).
  const expBox = add(body, 'div', '', 'hp-climb-exp');
  const expHead = add(expBox, 'div', '', 'hp-climb-exp-head');
  add(expHead, 'strong', 'Autonomous harder practice (opt-in)');
  add(expHead, 'span', 'No changes kept', 'hp-climb-pill');
  add(expBox, 'p',
    'Runs all 30 public questions twice with your current model (tool-free). After the baseline, Argos picks one temporary prompt prefix to test with a 30-second skip preview. No instructions, models, or validation sets change.',
    'hp-climb-exp-copy');
  const expActions = add(expBox, 'div', '', 'hp-climb-exp-actions');
  const expBtn = add(expActions, 'button', 'Run harder practice', 'hp-climb-btn hp-climb-btn-primary');
  expBtn.id = 'hp-climb-start-btn';
  expBtn.type = 'button';
  expBtn.disabled = true;
  const expStatus = add(expActions, 'span', 'Waiting for Auto Climb status…', 'hp-climb-exp-status');
  expStatus.id = 'hp-climb-run-status';
  expStatus.setAttribute('role', 'status');

  const sessionToken = new URLSearchParams(location.search).get('token') || '';
  let launching = false;
  let launchError = null;
  let latestState = null;

  function applyLauncherState(snap) {
    latestState = snap && typeof snap === 'object' ? snap : null;
    if (launching) return;
    const canRun = latestState !== null && latestState.available === true && latestState.can_start_harder_practice === true;
    expBtn.disabled = !canRun;
    if (latestState && latestState.mode === 'harder-practice' && latestState.active === true) {
      launchError = null;
      expStatus.textContent = 'Harder practice is running (' + String(latestState.phase || 'active').replaceAll('-', ' ') + ').';
    } else if (launchError) {
      expStatus.textContent = launchError;
    } else if (!latestState || latestState.available !== true) {
      expStatus.textContent = 'Auto Climb status unavailable.';
    } else if (!canRun) {
      expStatus.textContent = latestState.harder_practice_blocked_reason || 'Unavailable right now.';
    } else {
      expStatus.textContent = 'Ready · no changes kept · 30-second skip preview.';
    }
  }

  if (typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
    window.addEventListener('argos-auto-climb-state', ev => applyLauncherState(ev?.detail));
    if (typeof window.dispatchEvent === 'function') {
      window.dispatchEvent(new Event('argos-auto-climb-state-request'));
    }
  }

  expBtn.onclick = async () => {
    if (launching || expBtn.disabled) return;
    launching = true;
    launchError = null;
    expBtn.disabled = true;
    expStatus.textContent = 'Starting harder practice…';
    try {
      const res = await fetch('/api/auto-climb/start-harder-practice', {
        method: 'POST',
        cache: 'no-store',
        headers: {'X-Argos-Token': sessionToken},
      });
      const data = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(data.error || 'Could not start harder practice.');
      expStatus.textContent = 'Started · follow progress in Auto Climb above.';
      if (typeof window !== 'undefined' && typeof window.dispatchEvent === 'function') {
        window.dispatchEvent(new Event('argos-auto-climb-refresh'));
      }
    } catch (err) {
      launchError = err?.message || 'Could not start harder practice.';
      expStatus.textContent = launchError;
    } finally {
      launching = false;
      applyLauncherState(latestState);
    }
  };

  add(body, 'p',
    'Single calibration run on public practice questions (' + hp.settings.num_predict.toLocaleString() +
    '-token cap, no tools). Manual review and opt-in experiment are practice only — they never change everyday instructions, models, synthetic gates, or run unrelated GPU workloads.',
    'hp-climb-note');

  mount.hidden = false;
}

if (byId('harder-practice')) initHarderPractice();
if (byId('hp-climb-focus')) initHarderClimbFocus();

/* Existing Test lab Qwen4 orbit and report map (runs only when #rings is present). */
if (byId('rings')) {
  const suites = ['General', 'Archive', 'Hard', 'Refusals'];
  const labels = {pass:'Correct', miss:'Missed', review:'Needs review', error:'Run issue'};
  const count = (cells, state) => cells.filter(c => c[1] === state).length;
  const percent = cells => cells.length ? (100 * count(cells,'pass') / cells.length).toFixed(1)+'%' : '—';
  let selected = '', paused = false, data, loading = false, previous;
  function inspect() {
    const cases = byId('cases');
    cases.replaceChildren();
    document.querySelectorAll('.block').forEach(b => b.setAttribute('aria-pressed', String(b.id === selected)));
    byId('detail').textContent = 'Select a block to inspect individual cases.';
    if (!selected) return;
    const [,i,j] = selected.split('-');
    const report = data.rows[i][j];
    byId('detail').textContent = document.getElementById(selected).ariaLabel +
      (report ? ' · '+new Date(report.updated*1000).toLocaleString()+' · '+report.file : '');
    for (const [id,state,note] of report?.cells || []) {
      const item = add(cases,'div');
      add(item,'i','',state);
      item.append(' '+id);
      add(item,'span',labels[state]+(note && note!==state ? ' · '+note : ''));
    }
  }
  const palette = {pass:'#48eed0',miss:'#ffbf65',review:'#899fff',error:'#ff597c'};
  const svgEl = (parent,tag,attrs,text='')=>{
    const node=document.createElementNS('http://www.w3.org/2000/svg',tag);
    for(const [key,value] of Object.entries(attrs)) node.setAttribute(key,value);
    node.textContent=text;
    parent.append(node);
    return node;
  };
  function label(parent,x,y,text,size,fill='#e5f2ff',anchor='middle'){
    return svgEl(parent,'text',{x,y,'font-size':size,fill,'text-anchor':anchor,'font-weight':600},text);
  }
  let highlight=-1, frame=0, lastRows;
  function spotlight() {
    const panel = byId('spotlight');
    panel.replaceChildren();
    const reports = data.rows.flatMap((row,i)=>row.map((r,j)=>r && {i,j,...r})).filter(Boolean)
      .sort((a,b)=>b.updated-a.updated);
    const partial = reports.filter(r=>r.cells.length<data.sizes[r.j] && data.now-r.updated<300);
    const target = highlight>=0 ? reports.find(r=>r.i===highlight) : partial[0] || reports[0];
    if (!target) {panel.hidden=true;return;}
    panel.hidden=false;
    const {i,j}=target;
    add(panel,'p',highlight>=0?'Selected model':partial.length?'Recent progress':'Latest report','hp-kicker');
    add(panel,'strong','Qwen4 35B-A3B · '+(data.tags?.[i] || data.names[i]));
    add(panel,'p',suites[j]+' · '+target.cells.length+'/'+data.sizes[j]+' recorded · '+new Date(target.updated*1000).toLocaleString());
    const general=data.rows[i][0], best=general?.prior_best;
    if (!general) return;
    const points=count(general.cells,'pass');
    const delta=best ? points-best.correct : 0;
    const gap=delta ? Math.abs(delta)+' '+(delta>0?'ahead of':'behind') : 'tied with';
    add(panel,'p','General ability · '+points+'/'+general.cells.length+' correct'+
      (best?' · '+gap+' previous best '+best.correct+'/'+data.sizes[0]+' ('+best.models.join(', ')+')':' · No earlier matching baseline'));
  }
  function orbit() {
    spotlight();
    cancelAnimationFrame(frame);
    frame=0;
    const svg=byId('rings'), tracks=byId('tracks'), replay=byId('replay');
    replay.textContent='Play back questions';
    svg.replaceChildren();
    tracks.replaceChildren();
    const {rows,names,sizes}=data;
    const n=sizes.reduce((a,b)=>a+b,0);
    const point=(r,a)=>[255+r*Math.sin(a),218-r*Math.cos(a)];
    const ticks=[];
    const step=(2*Math.PI-.32)/n;
    for(let i=0;i<4;i++){
      const offset=sizes.slice(0,i).reduce((a,b)=>a+b,0);
      const a=step*offset+.08*i;
      const [x,y]=point(202,a);
      const [u,v]=point(110,a);
      svgEl(svg,'line',{x1:x,y1:y,x2:u,y2:v,stroke:'#355066'});
      const right=i===0;
      label(svg,right?502:8,[61,397,113,29][i],suites[i],13,'#b9c8d6',right?'end':'start');
    }
    svgEl(svg,'circle',{cx:255,cy:218,r:103,fill:'#101d2b',stroke:'#355066','stroke-dasharray':'2 5'});
    const headline=label(svg,255,184,'',13,'#b9c8d6');
    const number=label(svg,255,236,'',46,'#edf4fa');
    const subtitle=label(svg,255,263,'',14,'#b9c8d6');
    const totalLabel=label(svg,255,286,'',13,'#9fe9de');

    const choose=i=>{highlight=highlight===i?-1:i; selected=''; inspect(); orbit();};
    rows.forEach((row,i)=>{
      const radius=120+i*17;
      const g=svgEl(svg,'g',{opacity:highlight<0||highlight===i?1:.18});

      const btn=add(tracks,'button',names[i]);

      btn.setAttribute('aria-pressed',String(highlight===i));
      btn.onclick=()=>{choose(i);tracks.children[i].focus({preventScroll:true});};
      let k=0;
      sizes.forEach((size,j)=>{
        const block=svgEl(g,'g',{cursor:'pointer'});
        block.onclick=()=>{
          byId('filter').value=String(j);
          highlight=i;
          selected='block-'+i+'-'+j;
          render();
          byId(selected).focus();
          byId('detail').scrollIntoView({block:'center'});
        };
        for(let t=0;t<size;t++,k++){
          const a=step*(k+.5)+.08*j+.04;
          const [x,y]=point(radius-5.5,a),[u,v]=point(radius+5.5,a);
          const cell=row[j]?.cells[t];
          const color=palette[cell?.[1]] || '#25394f';
          const mark=svgEl(block,'line',{x1:x,y1:y,x2:u,y2:v,stroke:color,'stroke-width':radius*step*.71});
          svgEl(mark,'title',{},names[i]+' · '+suites[j]+' · '+(cell?cell[0]+' / '+labels[cell[1]]:'No result'));
          if(lastRows && cell && !lastRows[i][j]?.cells[t] && !paused) mark.classList.add('fresh');
          ticks.push({mark,k,i,color,cell});
        }
      });
    });
    lastRows=rows;
    const scope=ticks.filter(t=>highlight===-1 || t.i===highlight);
    function stats(limit){
      const done=scope.filter(t=>t.k<limit && t.cell).length;
      headline.textContent=limit<n?'Replay '+limit+' of '+n:highlight<0?'All models':names[highlight];
      number.textContent=(100*done/scope.length).toFixed(1)+'%';
      subtitle.textContent=done+' / '+scope.length+' recorded';
      totalLabel.textContent=limit<n?'Question order':'Coverage';
    }
    stats(n);
    byId('caption').textContent='Inner to outer rings. Select a model to focus it, or choose a section for individual questions.';
    replay.onclick=()=>{
      if(frame){orbit();return;}
      replay.textContent='Stop playback';
      const start=performance.now();
      let prev=-1;
      function draw(time){
        const limit=Math.min(n,Math.floor((time-start)/65));
        if(limit!==prev){
          for(const t of ticks) {
            if(prev<0 || t.k>=prev-1 && t.k<=limit)
              t.mark.setAttribute('stroke',t.k===limit?'#fff':t.k<limit?t.color:'#25394f');
          }
          stats(limit);
          prev=limit;
        }
        if(limit<n) frame=requestAnimationFrame(draw);
        else {frame=0;replay.textContent='Play back questions';}
      }
      frame=requestAnimationFrame(draw);
    };
  }
  function misses() {
    const svg=byId('links'), {names,rows}=data;
    svg.replaceChildren();
    const sets=rows.map(row=>(row[0]?.cells||[]).filter(c=>c[1]==='miss').map(c=>c[0]));
    const ids=[...new Set(sets.flat())];
    const members=id=>sets.flatMap((s,i)=>s.includes(id)?[i]:[]);
    ids.sort((a,b)=>members(b).length-members(a).length || a.localeCompare(b));
    const shared=ids.filter(id=>members(id).length===names.length);
    byId('insight').textContent=shared.length?'Every model missed '+shared.join(' and ')+'.':
      ids.length?'No single question was missed by all models.':'No misses in the recorded results.';
    const height=Math.max(350,ids.length*38+35);
    svg.setAttribute('viewBox','0 0 490 '+height);
    const y=(i,n)=>48+(height-72)*i/Math.max(n-1,1);
    const edges=[];
    label(svg,5,16,'Model',13,'#a9bac9','start');
    label(svg,485,16,'Missed questions',13,'#a9bac9','end');
    sets.forEach((set,i)=>set.forEach(id=>{
      const a=y(i,names.length), b=y(ids.indexOf(id),ids.length);
      const color=members(id).length===names.length?'#ff778a':members(id).length>1?'#ffbf65':'#9d9aff';
      const path=svgEl(svg,'path',{d:'M 100 '+a+' C 228 '+a+' 231 '+b+' 357 '+b,fill:'none',stroke:color,'stroke-width':2.8});
      edges.push({i,id,path});
    }));
    const nodes=[];
    function show(key){
      for(const e of edges){
        const on=e.i===key||e.id===key;
        e.path.setAttribute('opacity',on?1:key==null ? .68 : .08);
        e.path.classList.toggle('lit',on);
      }
      for(const [value,rect] of nodes) rect.setAttribute('stroke',value===key?'#6bf3da':'#344f69');
      byId('readout').textContent=typeof key==='number'?names[key]+' · '+(sets[key].join(', ') || 'No recorded misses'):
        key?key+' missed by '+members(key).map(i=>names[i]).join(', '):
        ids.length+' distinct cases · '+sets.flat().length+' misses. Select a model or case to trace its connections.';
    }
    let pinned=null;
    function node(key,text,x,cy,width,color){
      const g=svgEl(svg,'g',{tabindex:0,role:'button','aria-label':text});
      nodes.push([key,svgEl(g,'rect',{x,y:cy-15,width,height:30,rx:9,fill:'#10243a'})]);
      label(g,x+width/2,cy+5,text,14,color);
      g.onmouseenter=g.onfocus=()=>show(key);
      g.onmouseleave=g.onblur=()=>show(pinned);
      g.onclick=()=>{pinned=pinned===key?null:key;show(pinned);};
      g.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();g.onclick();}};
    }
    names.forEach((name,i)=>node(i,name,2,y(i,names.length),98,'#daedff'));
    ids.forEach((id,i)=>node(id,id+'  ×'+members(id).length,357,y(i,ids.length),131,
      shared.includes(id)?'#ff94a3':members(id).length>1?'#ffca7e':'#c3bdff'));
    show(null);
  }

  function render() {
    orbit();
    misses();
    const {names,rows,sizes,now} = data;
    const filter = Number(byId('filter').value);
    const cols = sizes.map((_,j)=>j).filter(j=>filter<0 || filter===j);
    const map = byId('map'), summary = byId('summary'), comparison = byId('comparison');
    const focus = document.activeElement.id;
    const scroll = byId('cases').scrollTop;
    for (const box of [map,summary,comparison]) box.replaceChildren();
    map.classList.toggle('single',filter>=0);
    add(map,'span');
    for (const j of cols) add(map,'div',suites[j],'suite');
    const all = [], general = [];
    rows.forEach((row,i)=>{
      add(map,'strong',names[i]);
      for (const j of cols) {
        const report = row[j], cells = report?.cells || [];
        all.push(...cells);
        if (!j) general.push(...cells);
        const active = report && cells.length<sizes[j] && now-report.updated<300 && !paused;
        const b = add(map,'button','','block s'+j+(active?' active':''));
        b.id = 'block-'+i+'-'+j;
        b.title = b.ariaLabel = names[i]+' · '+suites[j]+' · '+cells.length+'/'+sizes[j]+' recorded · '+
          count(cells,'error')+' issues'+(j===0?' · '+count(cells,'miss')+' missed':'');
        b.onclick = ()=>{ selected = selected===b.id ? '' : b.id; highlight=selected?i:-1; orbit(); inspect(); };
        for (let k=0;k<sizes[j];k++) {
          const cell = cells[k];
          const tile = add(b,'i','',cell?.[1] || (k===cells.length?'next':''));
          if (cell) tile.title = cell[0]+' · '+labels[cell[1]]+' · '+cell[2];
        }
      }
      const scored = row[0]?.cells || [];
      const bar = add(comparison,'div','','bar');
      add(bar,'strong',names[i]);
      const p = add(bar,'progress');
      p.max = scored.length || 1;
      p.value = count(scored,'pass');
      p.setAttribute('aria-label',names[i]+' general accuracy');
      add(bar,'b',percent(scored)+' · '+p.value+'/'+scored.length);
      const attempts = row.flatMap(r=>r?.cells || []);
      add(bar,'span',attempts.length+' recorded · '+count(attempts,'error')+' issues');
    });
    const total = names.length*cols.reduce((n,j)=>n+sizes[j],0);
    for (const [label,value] of [
      ['Cases recorded',all.length+' / '+total],
      [filter>0?'No result': 'General accuracy',filter>0?total-all.length:percent(general)],
      ['Needs review',count(all,'review')],['Run issues',count(all,'error')]
    ]) add(add(summary,'div',label),'b',value);
    inspect();
    byId('cases').scrollTop = scroll;
    if (focus.startsWith('block-')) byId(focus)?.focus({preventScroll:true});
  }
  function showOrbitState(kind, message) {
    const empty = byId('orbit-empty');
    const summaryState = byId('orbit-summary-state');
    if (summaryState) {
      summaryState.textContent = kind === 'unavailable' ? 'Reports drive unavailable' :
        kind === 'error' ? 'Could not load' :
        kind === 'empty' ? 'No reports yet' : message;
    }
    if (!empty) return;
    if (kind === 'ready') { empty.hidden = true; empty.replaceChildren(); return; }
    empty.hidden = false;
    empty.replaceChildren();
    add(empty, 'strong', kind === 'unavailable' ? 'The reports drive is not connected.' :
      kind === 'error' ? 'Could not load comparison reports.' : 'No Qwen4 comparison reports yet.');
    add(empty, 'p', kind === 'unavailable'
      ? 'Connect the reports drive to see extra Qwen4 comparison reports here. Your harder practice results above are already saved.'
      : kind === 'error'
        ? 'Check that Argos is running and try again.'
        : 'Start a test to record new comparison results.');
    const actions = add(empty, 'div', '', 'adv-actions');
    const retry = add(actions, 'button', 'Try again', 'adv-btn');
    retry.type = 'button';
    retry.onclick = () => { previous = null; update(); };
    if (window.argosWorkspace?.route?.('evaluate')) {
      const link = add(actions, 'a', 'Go to Run a test', 'adv-btn adv-btn-primary');
      link.href = window.argosWorkspace.href('evaluate');
    }
  }
  async function update() {
    if (paused || loading || document.hidden) return;
    loading = true;
    try {
      const response = await fetch('/api/tests',{cache:'no-store',headers:{'X-Argos-Token':new URLSearchParams(location.search).get('token')}});
      if (!response.ok) throw Error();
      const next = await response.json();
      if (paused) return;
      data = next;
      const recent = [];
      let recordedCount = 0;
      data.rows.forEach((row,i)=>row.forEach((r,j)=>{
        if (r) recordedCount += r.cells.length;
        if (r && r.cells.length<data.sizes[j] && data.now-r.updated<300)
          recent.push(data.names[i]+' '+suites[j]+' '+r.cells.length+'/'+data.sizes[j]);
      }));
      const key = JSON.stringify([data.rows,recent]);
      if (key!==previous) {render(); previous = key;}
      if (!data.available) {
        showOrbitState('unavailable');
        byId('status').textContent = 'Reports drive unavailable';
      } else if (!recordedCount) {
        showOrbitState('empty');
        byId('status').textContent = 'Checked ' + new Date().toLocaleTimeString();
      } else {
        showOrbitState('ready', recent.length ? recent.length + ' active' : recordedCount + ' recorded');
        byId('status').textContent = (recent.length ? 'Recent activity · ' + recent.join(', ') : 'Checked') + ' · ' + new Date().toLocaleTimeString();
      }
    } catch {
      if (!paused) {
        showOrbitState('error');
        byId('status').textContent = 'Update failed · ' + (data ? 'Showing last results' : 'Retrying');
      }
    } finally {loading = false;}
  }
  byId('filter').onchange = ()=>{selected=''; if(data) render();};
  byId('pause').onclick = ()=>{
    paused = !paused;
    byId('pause').setAttribute('aria-pressed', String(paused));
    byId('pause').textContent = paused ? 'Resume updates' : 'Pause updates';
    if (paused) {byId('status').textContent='Updates paused'; if(data) render();}
    else {previous=null; update();}
  };
  // The newest run of any test, from the same activity feed Home uses.
  function showLastTest(activity) {
    const line = byId('tests-last'), argos = window.argosWorkspace;
    const run = (activity?.runs || []).find(row => row.status === 'running') || activity?.runs?.[0];
    line.hidden = !run;
    if (!run) return;
    const model = String(run.model || '').split(',').map(tag => argos.friendlyModel(tag)).filter(Boolean).join(' and ');
    const count = argos.formatRunProgress(run);
    const when = run.updated ? new Date(run.updated) : null;
    const whenText = when && !Number.isNaN(when.getTime())
      ? ' (' + when.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' }) + ')'
      : '';
    const what = argos.formatSuiteTitle(run.title) + (model ? ' with ' + model : '') + whenText;
    line.textContent = run.status === 'running' ? 'Running now: ' + what + (count ? ', ' + count : '') + '.'
      : run.status === 'complete' ? 'Last test: ' + what + '. ' + (run.score ? count : 'No score reported') + '.'
      : 'Last test: ' + what + '. ' + (run.status === 'stale' ? 'Its updates stopped' : 'It did not finish') + (count ? ' (' + count + ')' : '') + '.';
  }
  if (window.argosWorkspace?.activity) showLastTest(window.argosWorkspace.activity);
  window.addEventListener('argos-activity', event => { if (event.detail) showLastTest(event.detail); });
  // Poll extra comparison reports only while their disclosure is open.
  let orbitTimer = 0;
  const orbitFold = byId('orbit-disclosure');
  function syncOrbitPolling() {
    if (orbitTimer) { window.clearInterval(orbitTimer); orbitTimer = 0; }
    if (orbitFold && orbitFold.open && !paused) {
      update();
      orbitTimer = window.setInterval(update, 5000);
    }
  }
  if (orbitFold) {
    orbitFold.addEventListener('toggle', syncOrbitPolling);
    if (orbitFold.open) syncOrbitPolling();
  } else {
    update();
    orbitTimer = window.setInterval(update, 5000);
  }
}

/* Score history from GET /api/score-history (first on Test results). */
if (byId('score-history')) {
  const VERDICT_TEXT = {
    'every-run-higher': 'Better since the change',
    'every-run-lower': 'Worse since the change',
    overlaps: 'No clear change',
    'too-few-runs': 'Too few runs to tell',
    first: 'First setup'
  };
  // The closest comparison is not always the setup just before, so it says which side did better.
  const NEAR_TEXT = {
    'every-run-higher': 'Every run with the newer setup scored higher',
    'every-run-lower': 'Every run with the newer setup scored lower',
    overlaps: 'The scores overlap, so there is no clear difference'
  };
  const VERDICT_TONE = {
    'every-run-higher': 'pass',
    'every-run-lower': 'fail',
    overlaps: '',
    'too-few-runs': 'warn',
    first: 'info'
  };
  const SVG_NS = 'http://www.w3.org/2000/svg';
  const normModel = raw => String(raw || '').replace(/^ollama\//i, '').trim();
  const fmtInt = n => Number(n).toLocaleString();
  const versionParts = v => String(v || '').split('.').map(part => (/^\d+$/.test(part) ? Number(part) : part));
  function compareVersions(a, b) {
    const pa = versionParts(a);
    const pb = versionParts(b);
    const len = Math.max(pa.length, pb.length);
    for (let i = 0; i < len; i++) {
      const av = pa[i] ?? 0;
      const bv = pb[i] ?? 0;
      if (typeof av === 'number' && typeof bv === 'number') {
        if (av !== bv) return av - bv;
      } else {
        const cmp = String(av).localeCompare(String(bv));
        if (cmp) return cmp;
      }
    }
    return 0;
  }
  function friendlyTest(name) {
    const formatted = window.argosWorkspace?.formatSuiteTitle?.(name);
    if (formatted && formatted !== 'Recorded run') return formatted;
    return String(name || 'Test').replace(/[-_]+/g, ' ').replace(/^./, c => c.toUpperCase());
  }
  function friendlyModelText(tag) {
    const label = window.argosWorkspace?.friendlyModel?.(tag);
    return label || String(tag || 'Unknown model');
  }
  function formatVal(value, unit) {
    if (value === null || value === undefined) return 'not recorded';
    if (typeof value === 'boolean') return value ? 'on' : 'off';
    if (typeof value === 'number') return fmtInt(value) + (unit ? ' ' + unit : '');
    return String(value);
  }
  function formatChange(change) {
    const key = change?.setting;
    const from = change?.from;
    const to = change?.to;
    if (key === 'answer_limit') {
      const unit = to === null || to === undefined ? '' : ' tokens';
      return 'Answer limit ' + formatVal(from, '') + ' → ' + formatVal(to, '') + unit;
    }
    if (key === 'context') {
      const unit = to === null || to === undefined ? '' : ' tokens';
      return 'Context ' + formatVal(from, '') + ' → ' + formatVal(to, '') + unit;
    }
    if (key === 'thinking') {
      if (from === false && to === true) return 'Thinking on';
      if (from === true && to === false) return 'Thinking off';
      return 'Thinking ' + formatVal(from, '') + ' → ' + formatVal(to, '');
    }
    if (key === 'temperature') {
      return 'Temperature ' + formatVal(from, '') + ' → ' + formatVal(to, '');
    }
    if (key === 'instructions') {
      if (from == null && to != null) return 'Instructions recorded';
      if (to == null) return 'Instructions not recorded';
      return 'New instructions';
    }
    if (key === 'model_build') return 'Different model file';
    if (key === 'other') return 'Other settings';
    return String(key || 'Setting') + ' ' + formatVal(from, '') + ' → ' + formatVal(to, '');
  }
  function svgNode(parent, tag, attrs, text) {
    const el = document.createElementNS(SVG_NS, tag);
    for (const [k, v] of Object.entries(attrs || {})) el.setAttribute(k, String(v));
    if (text !== undefined && text !== null) el.textContent = String(text);
    parent.append(el);
    return el;
  }
  function lineKey(line) {
    return [line.model, line.path, line.test, line.version].join('|');
  }
  function newestCreated(line) {
    return line.points?.length ? String(line.points[line.points.length - 1].created || '') : '';
  }
  function partitionLines(lines) {
    const latestByTest = new Map();
    for (const line of lines) {
      if (line.path !== 'assistant') continue;
      const cur = latestByTest.get(line.test);
      if (!cur || compareVersions(line.version, cur.version) > 0) latestByTest.set(line.test, line);
    }
    let current = [...latestByTest.values()];
    if (!current.length) {
      const modelOnlyLatest = new Map();
      for (const line of lines) {
        const cur = modelOnlyLatest.get(line.test);
        if (!cur || compareVersions(line.version, cur.version) > 0) modelOnlyLatest.set(line.test, line);
      }
      current = [...modelOnlyLatest.values()];
    }
    const currentKeys = new Set(current.map(lineKey));
    const older = lines.filter(line => !currentKeys.has(lineKey(line)));
    current.sort((a, b) => newestCreated(b).localeCompare(newestCreated(a)) || a.test.localeCompare(b.test));
    older.sort((a, b) => newestCreated(b).localeCompare(newestCreated(a)) || a.test.localeCompare(b.test));
    return { current, older };
  }
  function headlineFor(line) {
    const pts = line.points || [];
    const name = friendlyTest(line.test);
    if (!pts.length) return name + ': no saved runs.';
    const last = pts[pts.length - 1];
    if (pts.length === 1) return name + ': ' + last.correct + ' of ' + line.total + ' on the only saved run.';
    const before = pts.slice(0, -1);
    const orderedByTime = before.every(p => String(p.created || '') <= String(last.created || ''));
    const bestBefore = Math.max(...before.map(p => Number(p.correct) || 0));
    return name + ': ' + last.correct + ' of ' + line.total + ' on the ' +
      (orderedByTime ? 'latest run' : 'last listed run') + '. The best run before it was ' + bestBefore + '.';
  }
  function formatDateLocal(iso) {
    if (!iso) return 'Date unavailable';
    const d = new Date(iso);
    return Number.isNaN(d.getTime()) ? String(iso) : d.toLocaleString(undefined, { dateStyle: 'medium', timeStyle: 'short' });
  }
  function formatDateShort(iso) {
    if (!iso) return '—';
    const d = new Date(iso);
    return Number.isNaN(d.getTime()) ? '—' : d.toLocaleDateString(undefined, { month: 'short', day: 'numeric' });
  }
  function timeMs(iso) {
    if (!iso) return 0;
    const ms = Date.parse(iso);
    return Number.isFinite(ms) ? ms : 0;
  }
  function pointsOrdered(line) {
    const pts = line?.points || [];
    if (pts.length <= 1) return true;
    const lastMs = timeMs(pts[pts.length - 1].created);
    return pts.slice(0, -1).every(p => timeMs(p.created) <= lastMs);
  }
  function countSummarySentence(current, improveCount, topCount) {
    if (!current.length) return '0 tests saved for this model.';
    const onlyModelOnly = current.every(l => l.path === 'model-only');
    const kind = onlyModelOnly ? ' model-only ' : ' ';
    const noun = current.length === 1 ? 'test' : 'tests';
    return current.length + kind + noun + ' saved. ' + improveCount + ' newest ' +
      (improveCount === 1 ? 'run' : 'runs') + ' under 90%, ' + topCount + ' at 90% or higher.';
  }
  function buildSparkline(line) {
    const svg = document.createElementNS(SVG_NS, 'svg');
    svg.setAttribute('class', 'sh-spark');
    svg.setAttribute('viewBox', '0 0 68 22');
    svg.setAttribute('aria-hidden', 'true');
    const pts = line.points || [];
    const total = Math.max(1, Number(line.total) || 1);
    const last = pts[pts.length - 1];
    const pct = last ? last.correct / total : 0;
    const stroke = pct >= 0.9 ? '#65d3c5' : '#f2b45a';
    svgNode(svg, 'line', { x1: 2, y1: 19, x2: 66, y2: 19, stroke: '#22364a', 'stroke-width': 1 });
    if (pts.length === 1) {
      const y = 19 - (pts[0].correct / total) * 16;
      svgNode(svg, 'circle', { cx: 34, cy: y.toFixed(1), r: 3, fill: stroke });
      return svg;
    }
    const coords = pts.map((p, idx) => {
      const x = 3 + (idx / (pts.length - 1)) * 62;
      const y = 19 - (Math.max(0, Math.min(total, p.correct)) / total) * 16;
      return [x.toFixed(1), y.toFixed(1)];
    });
    svgNode(svg, 'polyline', {
      points: coords.map(c => c.join(',')).join(' '),
      fill: 'none',
      stroke,
      'stroke-width': 1.6,
      'stroke-linejoin': 'round',
      'stroke-linecap': 'round'
    });
    const end = coords[coords.length - 1];
    svgNode(svg, 'circle', { cx: end[0], cy: end[1], r: 2.6, fill: stroke });
    return svg;
  }

  let historyData = null;
  let selectedModel = '';
  let userPickedModel = false;
  let selectedKey = '';
  let selectedPoint = 0;
  let olderLinesOpen = false;
  let olderStretchesOpen = false;
  let runDetailOpen = false;
  let loadingHistory = false;
  let lastRenderWidth = 0;
  let histReqSeq = 0;
  const isPhoneLayout = () => window.matchMedia('(max-width: 960px)').matches;
  const initialQuery = new URLSearchParams(location.search);
  let initialTestParam = (initialQuery.get('test') || '').trim().toLowerCase();
  let hadInitialTestParam = Boolean(initialTestParam);
  let missingTestName = '';
  let pendingAgain = initialQuery.get('again') === '1';
  let pendingKey = window.history.state?.key || '';
  let pendingCompare = (initialQuery.get('before') && initialQuery.get('after'))
    ? { before: initialQuery.get('before').trim(), after: initialQuery.get('after').trim(), fromUrl: true }
    : null;
  let compareSeq = 0;
  let compareData = null;
  let compareError = '';
  let compareLoading = false;
  let comparePair = null;
  let lapRecord = null;
  let lapPolling = false;
  let lapTimer = null;
  let confirmingRun = false;
  let startingLap = false;
  let cancellingLap = false;
  let lapError = '';
  let lapNotice = null; // { tone: 'done' | 'warn' | 'fail', text: string }
  let lastAnnounced = '';
  let wasRunningLap = false;
  let lastRunningSuites = [];
  let awaitingHistoryAfterRun = false;
  const argos = window.argosWorkspace;
  const isDesktop = Boolean(argos?.desktop);
  const lapApi = argos?.lap;
  const fmtDuration = secs => argos?.formatDuration ? argos.formatDuration(secs) : '';
  function lastRunTimeText(line) {
    const pts = line?.points || [];
    const last = pts[pts.length - 1];
    const dur = fmtDuration(last?.seconds);
    return dur ? 'The last run took ' + dur + '.' : 'The last run’s time is not known.';
  }
  function chatModelTag() {
    const raw = argos?.activity?.assistant || '';
    return raw ? String(raw).trim() : '';
  }
  function isChatModel(modelTag) {
    const chat = normModel(chatModelTag());
    return Boolean(chat) && normModel(modelTag) === chat;
  }
  function announcePolitely(text) {
    const el = byId('sh-run-live-announcer');
    if (!el || !text || text === lastAnnounced) return;
    lastAnnounced = text;
    el.textContent = text;
  }
  function activeLine() {
    if (!historyData || !selectedModel) return null;
    const { current, older } = partitionLines(currentModelLines());
    return [...current, ...older].find(line => lineKey(line) === selectedKey) || current[0] || older[0] || null;
  }
  function formatRefusal(err) {
    const msg = String(err?.message || '').trim();
    if (/game\s*mode/i.test(msg)) {
      return (msg.endsWith('.') ? msg : msg + '.') + ' Turn off Game mode on Home, then try again.';
    }
    if (err?.status === 409) {
      return (msg && !/could not be started/i.test(msg) ? msg + ' ' : '') +
        'Could not start the test. Another test may already be running, or Game mode may be on. Check Live tests or Home, then try again.';
    }
    return (msg || 'Could not start the test.') + ' Check that Argos is running and try again.';
  }
  // Redraw only when something changed, and keep keyboard focus inside the panel when it is redrawn.
  let runBarDrawn = '';
  function renderRunBar(line) {
    const running = lapRecord?.state === 'running';
    const now = JSON.stringify([line && [lineKey(line), line.runs, line.can_start], chatModelTag(), confirmingRun, startingLap,
      cancellingLap, lapError, lapNotice, running && [lapRecord.stage, lapApi?.describeProgress(lapRecord), lapApi?.suitesOf(lapRecord)]]);
    if (now === runBarDrawn) return;
    runBarDrawn = now;
    const body = byId('sh-run-body');
    const held = body && body.contains(document.activeElement) ? document.activeElement.textContent : null;
    drawRunBar(line);
    if (held === null || !body) return;
    const controls = [...body.querySelectorAll('a, button')];
    const next = body.querySelector('.sh-run-confirm h3') || controls.find(el => el.textContent === held && !el.disabled) ||
      controls.find(el => !el.disabled && !el.classList.contains('adv-btn-danger'));
    if (next) { if (next.tagName === 'H3') next.tabIndex = -1; next.focus(); }
  }
  // The run that just finished, found by its id: a part-size run is not in the history, and must not borrow an older score.
  function finishedRun(record) {
    const ids = new Set((record?.steps || []).filter(step => step.kind === 'ability' && step.run_id).map(step => step.run_id));
    for (const line of historyData?.lines || []) {
      const last = line.points?.[line.points.length - 1];
      if (last && ids.has(last.run_id)) return line;
    }
    return null;
  }
  function drawRunBar(line) {
    const bar = byId('sh-run-bar');
    const body = byId('sh-run-body');
    if (!bar || !body) return;
    body.replaceChildren();
    if (!line || !isDesktop) {
      bar.hidden = true;
      return;
    }
    bar.hidden = false;
    const running = lapRecord && lapRecord.state === 'running';
    if (running) {
      confirmingRun = false;
      const suites = lapApi ? lapApi.suitesOf(lapRecord) : [];
      const sameTest = suites.includes(line.test);
      const runLabel = suites.length
        ? suites.map(friendlyTest).join(', ')
        : (lapRecord.size ? String(lapRecord.size) + ' test' : 'A test');
      const progressText = lapApi ? lapApi.describeProgress(lapRecord) : 'Running…';
      add(body, 'p', (sameTest ? friendlyTest(line.test) : runLabel) + ': ' + progressText, 'sh-run-progress');
      if (!sameTest) {
        add(body, 'p', 'Another test is running right now, so you can’t start ' + friendlyTest(line.test) + ' until it finishes.', 'sh-run-reason');
      }
      const actions = add(body, 'div', '', 'sh-run-actions');
      if (argos?.route?.('watch')) {
        const live = add(actions, 'a', 'Live tests', 'adv-btn');
        live.href = argos.href('watch');
      }
      const cancelBtn = add(actions, 'button', cancellingLap ? 'Stopping…' : 'Cancel', 'adv-btn adv-btn-danger');
      cancelBtn.type = 'button';
      cancelBtn.disabled = cancellingLap || lapRecord.stage === 'cancelling';
      cancelBtn.onclick = handleCancelLap;
      return;
    }
    if (lapNotice) {
      const cls = lapNotice.tone === 'done' ? 'sh-run-done' : lapNotice.tone === 'fail' ? 'sh-run-error' : 'sh-run-note';
      const noticeRow = add(body, 'div', '', 'sh-run-notice-row');
      add(noticeRow, 'p', lapNotice.text, cls);
      if (lapNotice.compareBefore && lapNotice.compareAfter) {
        const cmpBtn = add(noticeRow, 'button', 'See what changed', 'adv-btn');
        cmpBtn.type = 'button';
        cmpBtn.onclick = () => openComparison(lapNotice.compareBefore, lapNotice.compareAfter, {
          updateUrl: true, scroll: true, test: lapNotice.compareTest || line.test
        });
      }
    }
    if (lapError) {
      add(body, 'p', lapError, 'sh-run-error');
    }
    const lastStretch = (line.stretches || [])[line.stretches.length - 1];
    const canOffer = Boolean(line.can_start) && isChatModel(line.model);
    if (confirmingRun && canOffer) {
      const box = add(body, 'div', '', 'sh-run-confirm');
      add(box, 'h3', 'Run ' + friendlyTest(line.test) + ' again?');
      const dl = add(box, 'dl', '', 'adv-dl');
      const chatRaw = chatModelTag();
      const modelDisplay = friendlyModelText(chatRaw) + (normModel(chatRaw) !== friendlyModelText(chatRaw) ? ' (' + normModel(chatRaw) + ')' : '');
      const lastPts = line.points || [];
      const lastDur = fmtDuration(lastPts[lastPts.length - 1]?.seconds);
      for (const [k, v] of [
        ['Test', friendlyTest(line.test) + ' (' + line.test + ' · ' + line.version + ')'],
        ['Questions', String(line.total)],
        ['Model that will answer', modelDisplay],
        ['Last run time', lastDur ? lastDur.replace(/^a/, 'A') : 'Not known']
      ]) {
        const item = add(dl, 'div');
        add(item, 'dt', k);
        add(item, 'dd', v);
      }
      add(box, 'p', 'A short speed test runs first. Chat may be slower while this test runs.', 'sh-run-reason');
      const actions = add(box, 'div', '', 'sh-run-actions');
      const startBtn = add(actions, 'button', startingLap ? 'Starting…' : 'Start test', 'adv-btn adv-btn-primary');
      startBtn.type = 'button';
      startBtn.disabled = startingLap;
      startBtn.onclick = () => handleStartLap(line);
      const cancelConfirm = add(actions, 'button', 'Not now', 'adv-btn');
      cancelConfirm.type = 'button';
      cancelConfirm.disabled = startingLap;
      cancelConfirm.onclick = () => {
        confirmingRun = false;
        lapError = '';
        renderRunBar(line);
      };
      return;
    }
    if (canOffer) {
      const row = add(body, 'div', '', 'sh-run-row');
      const btn = add(row, 'button', 'Run this test again', 'adv-btn adv-btn-primary');
      btn.type = 'button';
      btn.onclick = () => {
        lapError = '';
        lapNotice = null;
        confirmingRun = true;
        renderRunBar(line);
      };
      add(row, 'p', lastRunTimeText(line));
      if (lastStretch && lastStretch.runs === 1) {
        add(body, 'p', 'Only 1 run with the newest setup so far. It takes 2 to compare. If you have changed settings since, the next run starts a new setup.', 'sh-run-note');
      }
    } else {
      const chatRaw = chatModelTag();
      let reason;
      if (!chatRaw) {
        reason = 'Argos couldn’t confirm which model answers chat, so this can’t be run from here.';
      } else if (!isChatModel(line.model)) {
        reason = friendlyModelText(line.model) + ' is not the chat model, so this can’t be run from here.';
      } else if (line.path === 'model-only') {
        reason = 'This is a model-only run, so it can’t be run again from here.';
      } else {
        reason = 'This version of ' + friendlyTest(line.test) + ' can’t be run again from here.';
      }
      const row = add(body, 'div', '', 'sh-run-row');
      add(row, 'p', reason, 'sh-run-reason');
      add(row, 'p', lastRunTimeText(line));
    }
  }
  async function handleStartLap(line) {
    if (startingLap) return;
    startingLap = true;
    lapError = '';
    renderRunBar(line);
    try {
      const record = await lapApi.start('full', [line.test]);
      confirmingRun = false;
      applyLapRecord(record, true);
    } catch (err) {
      confirmingRun = false;
      lapError = formatRefusal(err);
      announcePolitely(lapError);
    } finally {
      startingLap = false;
      renderRunBar(activeLine());
    }
  }
  async function handleCancelLap() {
    if (cancellingLap) return;
    cancellingLap = true;
    lapError = '';
    renderRunBar(activeLine());
    try {
      const record = await lapApi.cancel();
      applyLapRecord(record, false);
    } catch (err) {
      lapError = formatRefusal(err);
    } finally {
      cancellingLap = false;
      renderRunBar(activeLine());
    }
  }
  function scheduleLapPoll() {
    if (lapPolling || !isDesktop || !lapApi) return;
    if (lapTimer) { window.clearTimeout(lapTimer); lapTimer = null; }
    lapPolling = true;
    lapTimer = window.setTimeout(async () => {
      lapPolling = false;
      lapTimer = null;
      try {
        const record = await lapApi.get();
        applyLapRecord(record, false);
      } catch (_) {
        if (lapRecord && lapRecord.state === 'running') scheduleLapPoll();
      }
    }, 1500);
  }
  async function applyLapRecord(record, justStarted) {
    const prevRunning = wasRunningLap;
    lapRecord = record;
    const running = Boolean(record && record.state === 'running');
    if (running) {
      wasRunningLap = true;
      const suites = lapApi ? lapApi.suitesOf(record) : [];
      if (suites.length) lastRunningSuites = suites;
      const stage = String(record.stage || '');
      const prog = record.progress;
      if (justStarted) announcePolitely('Test started. A short speed test runs first.');
      else if (stage === 'cancelling') announcePolitely('Stopping the test.');
      else if (stage.startsWith('ability:') && prog && Number.isFinite(prog.total) && prog.total > 0) {
        const done = Number(prog.completed) || 0;
        if (done === 0 || done === prog.total || done % 5 === 0) {
          announcePolitely(lapApi.describeProgress(record));
        }
      }
      renderRunBar(activeLine());
      scheduleLapPoll();
      return;
    }
    wasRunningLap = false;
    if (prevRunning) {
      const outcome = record?.outcome || record?.state || '';
      const finishedSuites = (lapApi ? lapApi.suitesOf(record) : []);
      const targetSuite = finishedSuites[0] || lastRunningSuites[0] || '';
      lastRunningSuites = [];
      if (outcome === 'completed' && record?.complete) {
        awaitingHistoryAfterRun = true;
        if (targetSuite) initialTestParam = targetSuite;
        await loadHistory();
        const refreshed = finishedRun(record);
        if (refreshed) {
          const pts = refreshed.points;
          const last = pts[pts.length - 1];
          let summary;
          if (pts.length === 1) {
            summary = friendlyTest(refreshed.test) + ', ' + last.correct + ' of ' + refreshed.total + ' on the first saved run.';
          } else {
            const before = pts.slice(0, -1);
            const bestBefore = Math.max(...before.map(p => Number(p.correct) || 0));
            summary = friendlyTest(refreshed.test) + ', ' + last.correct + ' of ' + refreshed.total + '. The best run before it was ' + bestBefore + '.';
          }
          const stepIds = new Set((record?.steps || []).filter(step => step.kind === 'ability' && step.run_id).map(step => step.run_id));
          const finIdx = Math.max(0, pts.findIndex(p => stepIds.has(p.run_id)));
          lapNotice = {
            tone: 'done',
            text: 'Finished: ' + summary,
            compareBefore: finIdx > 0 ? pts[finIdx - 1].run_id : '',
            compareAfter: finIdx > 0 ? pts[finIdx].run_id : '',
            compareTest: refreshed.test
          };
          announcePolitely('Test finished. ' + summary);
        } else {
          lapNotice = { tone: 'done', text: 'Test finished. It ran part of a test, or its result could not be read, so it is not in Score history. See Run a test for its result.' };
          announcePolitely('Test finished.');
        }
        awaitingHistoryAfterRun = false;
      } else if (outcome === 'cancelled') {
        lapNotice = { tone: 'warn', text: 'The test was cancelled. Partial results are not added to Score history. Select Run this test again when you are ready.' };
        announcePolitely('The test was cancelled.');
      } else if (/^(Busy|Paused)$/.test(record?.error_category || '')) {
        lapNotice = { tone: 'fail', text: 'The test did not start. Another test, a campaign or Game mode is using the model. Check Live tests, then try again.' };
        announcePolitely('The test did not start.');
      } else {
        lapNotice = { tone: 'fail', text: 'The test did not finish cleanly. Check Live tests for details, then try again when ready.' };
        announcePolitely('The test did not finish cleanly.');
      }
    }
    renderRunBar(activeLine());
  }
  async function checkActiveLap() {
    if (!isDesktop || !lapApi) return;
    try {
      const record = await lapApi.get();
      applyLapRecord(record, false);
    } catch (_) {
      renderRunBar(activeLine());
    }
  }

  function setFold(el, next) {
    if (!el || el.open === next) return;
    el.dataset.syncing = '1';
    el.open = next;
  }
  function tokenHeaders() {
    const t = new URLSearchParams(location.search).get('token') ||
      document.querySelector('meta[name="argos-token"]')?.content || '';
    return t ? { 'X-Argos-Token': t } : {};
  }
  function showState(title, detail, showActions) {
    const box = byId('sh-state');
    const layout = byId('sh-layout');
    layout.hidden = true;
    box.hidden = false;
    box.replaceChildren();
    add(box, 'strong', title);
    add(box, 'p', detail);
    if (showActions) {
      const actions = add(box, 'div', '', 'adv-actions');
      const retry = add(actions, 'button', 'Try again', 'adv-btn');
      retry.type = 'button';
      retry.onclick = loadHistory;
      if (window.argosWorkspace?.route?.('evaluate')) {
        const go = add(actions, 'a', 'Go to Run a test', 'adv-btn adv-btn-primary');
        go.href = window.argosWorkspace.href('evaluate');
      }
    }
  }
  function allModels() {
    const seen = new Map();
    for (const line of historyData?.lines || []) {
      if (!seen.has(line.model)) seen.set(line.model, line);
    }
    return [...seen.keys()];
  }
  function resolveDefaultModel(models) {
    const chatTag = normModel(window.argosWorkspace?.activity?.assistant);
    if (chatTag) {
      const exact = models.find(m => normModel(m) === chatTag);
      if (exact) return exact;
    }
    return models[0] || '';
  }
  function currentModelLines() {
    return (historyData?.lines || []).filter(line => line.model === selectedModel);
  }
  function renderModelMenu(models) {
    const wrap = byId('sh-model-wrap');
    const select = byId('sh-model');
    if (models.length <= 1) {
      wrap.hidden = true;
      return;
    }
    wrap.hidden = false;
    select.replaceChildren();
    for (const tag of models) {
      const opt = document.createElement('option');
      opt.value = tag;
      const friendly = friendlyModelText(tag);
      const short = normModel(tag);
      opt.textContent = friendly !== short ? friendly + ' (' + short + ')' : short;
      select.append(opt);
    }
    select.value = selectedModel;
  }
  function placeDetailPanel(active) {
    const panel = byId('sh-detail-panel');
    const slot = byId('sh-detail-slot');
    if (!panel || !slot) return;
    if (!active) {
      panel.hidden = true;
      if (panel.parentElement !== slot) slot.append(panel);
      return;
    }
    panel.hidden = false;
    if (isPhoneLayout()) {
      const targetWrap = [...document.querySelectorAll('#sh-tests .sh-row-wrap')].find(el => el.dataset.lineKey === lineKey(active));
      if (targetWrap) {
        if (panel.parentElement !== targetWrap) targetWrap.append(panel);
        return;
      }
    }
    if (panel.parentElement !== slot) slot.append(panel);
  }
  function renderPointDetail(line) {
    const host = byId('sh-point-detail');
    host.replaceChildren();
    const pts = line.points || [];
    if (!pts.length) return;
    const idx = Math.max(0, Math.min(pts.length - 1, selectedPoint));
    selectedPoint = idx;
    const p = pts[idx];
    const stretchIdx = (line.stretches || []).findIndex(s => idx >= s.first && idx <= s.last);
    const stretch = stretchIdx >= 0 ? line.stretches[stretchIdx] : null;
    const pct = line.total > 0 ? Math.round((p.correct / line.total) * 100) : 0;

    const top = add(host, 'div', '', 'sh-point-top');
    const sum = add(top, 'div', '', 'sh-point-summary');
    add(sum, 'strong', 'Run ' + (idx + 1) + ' of ' + pts.length + ' · ' + p.correct + ' of ' + line.total + ' (' + pct + '%)');
    add(sum, 'span', formatDateLocal(p.created) + (stretch ? ' · Setup ' + (stretchIdx + 1) + ' (' + (VERDICT_TEXT[stretch.verdict] || stretch.verdict) + ')' : ''));

    const fold = add(host, 'details', '', 'adv-details adv-fold sh-run-detail-fold');
    fold.id = 'sh-run-detail-fold';
    fold.open = runDetailOpen;
    fold.addEventListener('toggle', () => {
      if (fold.dataset.syncing) { delete fold.dataset.syncing; return; }
      runDetailOpen = fold.open;
    });
    const summary = add(fold, 'summary', 'Run details and compare');
    summary.className = 'sh-run-detail-summary';
    const body = add(fold, 'div', '', 'adv-details-body');

    const nav = add(body, 'div', '', 'sh-point-nav');
    const prevBtn = add(nav, 'button', '← Older', 'adv-btn');
    prevBtn.type = 'button';
    prevBtn.disabled = idx <= 0;
    prevBtn.onclick = () => selectPoint(line, idx - 1, false);
    const nextBtn = add(nav, 'button', 'Newer →', 'adv-btn');
    nextBtn.type = 'button';
    nextBtn.disabled = idx >= pts.length - 1;
    nextBtn.onclick = () => selectPoint(line, idx + 1, false);

    const setup = p.setup || {};
    const dl = add(body, 'dl', '', 'adv-dl');
    const dur = fmtDuration(p.seconds);
    const fields = [
      ['Answer limit', formatVal(setup.answer_limit, 'tokens')],
      ['Context', formatVal(setup.context, 'tokens')],
      ['Thinking', formatVal(setup.thinking, '')],
      ['Temperature', formatVal(setup.temperature, '')],
      ['Time taken', dur || 'not recorded'],
      ['Instructions', setup.instructions ? 'Recorded (' + setup.instructions + ')' : 'not recorded'],
      ['Model file', setup.model_build ? 'Recorded (' + setup.model_build + ')' : 'not recorded'],
      ['Other settings', setup.other ? 'Recorded (' + setup.other + ')' : 'not recorded']
    ];
    for (const [k, v] of fields) {
      const box = add(dl, 'div');
      add(box, 'dt', k);
      add(box, 'dd', v);
    }
    if (pts.length >= 2) {
      const bar = add(body, 'div', '', 'sh-cmp-bar');
      const selId = 'sh-cmp-target';
      const lbl = add(bar, 'label', 'Compare with');
      lbl.htmlFor = selId;
      const sel = add(bar, 'select');
      sel.id = selId;
      const beforeIdx = idx > 0 ? idx - 1 : -1;
      let bestOtherIdx = -1;
      for (let i = 0; i < pts.length; i++) {
        if (i === idx) continue;
        if (bestOtherIdx < 0 || pts[i].correct > pts[bestOtherIdx].correct) bestOtherIdx = i;
      }
      const order = [];
      if (beforeIdx >= 0) order.push({ i: beforeIdx, note: beforeIdx === bestOtherIdx ? 'run before it · best other' : 'run before it' });
      if (bestOtherIdx >= 0 && bestOtherIdx !== beforeIdx) order.push({ i: bestOtherIdx, note: 'best other run' });
      for (let i = pts.length - 1; i >= 0; i--) {
        if (i === idx || i === beforeIdx || i === bestOtherIdx) continue;
        order.push({ i, note: '' });
      }
      for (const item of order) {
        const other = pts[item.i];
        const opt = document.createElement('option');
        opt.value = other.run_id;
        opt.dataset.index = String(item.i);
        opt.textContent = 'Run ' + (item.i + 1) + ' (' + other.correct + '/' + line.total + ', ' +
          formatDateLocal(other.created) + ')' + (item.note ? ' — ' + item.note : '');
        sel.append(opt);
      }
      const cmpBtn = add(bar, 'button', 'Compare', 'adv-btn');
      cmpBtn.type = 'button';
      cmpBtn.onclick = () => {
        const chosenOpt = sel.selectedOptions[0];
        const otherIdx = chosenOpt ? Number(chosenOpt.dataset.index) : -1;
        const otherPt = otherIdx >= 0 ? pts[otherIdx] : null;
        if (!otherPt) return;
        const tSel = Date.parse(p.created || '') || 0;
        const tOther = Date.parse(otherPt.created || '') || 0;
        const selOlder = tSel < tOther || (tSel === tOther && idx < otherIdx);
        const beforeId = selOlder ? p.run_id : otherPt.run_id;
        const afterId = selOlder ? otherPt.run_id : p.run_id;
        openComparison(beforeId, afterId, { updateUrl: true, scroll: true, test: line.test });
      };
    }
  }
  function formatCategory(raw) {
    const clean = String(raw || '').trim();
    if (!clean) return 'Other';
    if (clean === 'not_stated') return 'Not stated';
    return clean.replace(/[_-]+/g, ' ').replace(/^./, c => c.toUpperCase());
  }
  function syncCompareUrl(beforeId, afterId, testName) {
    const url = new URL(location.href);
    if (beforeId && afterId) {
      url.searchParams.set('before', beforeId);
      url.searchParams.set('after', afterId);
      if (testName) url.searchParams.set('test', testName);
    } else {
      url.searchParams.delete('before');
      url.searchParams.delete('after');
    }
    window.history.replaceState(window.history.state, '', url.pathname + url.search + url.hash);
  }
  // A comparison belongs to the test it was opened from, on the page and in its address.
  function leaveComparison() {
    if (compareData || compareError || compareLoading) closeComparison();
  }
  function closeComparison() {
    compareSeq++;
    compareData = null;
    compareError = '';
    compareLoading = false;
    comparePair = null;
    syncCompareUrl('', '', '');
    renderComparePanel();
  }
  function isNoisyQuestion(q) {
    const b = q?.runs?.before;
    const a = q?.runs?.after;
    const sideNoisy = side => side && side.of >= 2 && side.right > 0 && side.right < side.of;
    return Boolean(sideNoisy(b) || sideNoisy(a));
  }
  function renderComparePanel() {
    const panel = byId('sh-compare-panel');
    if (!panel) return;
    panel.replaceChildren();
    if (!compareLoading && !compareError && !compareData) {
      panel.hidden = true;
      return;
    }
    panel.hidden = false;
    const head = add(panel, 'div', '', 'sh-cmp-head');
    const titleWrap = add(head, 'div');
    const title = add(titleWrap, 'h3', 'What changed between two runs');
    title.id = 'sh-cmp-title';
    const closeBtn = add(head, 'button', 'Close comparison', 'adv-btn sh-cmp-btn-quiet');
    closeBtn.type = 'button';
    closeBtn.onclick = closeComparison;

    if (compareLoading) {
      add(panel, 'p', 'Loading question-by-question comparison…', 'sh-cmp-note');
      return;
    }
    if (compareError) {
      add(panel, 'p', compareError, 'sh-cmp-err');
      if (comparePair && !compareError.includes('cannot be compared') && !compareError.includes('not found') && !compareError.includes('Two different') && !compareError.includes('Both runs') && !compareError.includes('same questions')) {
        const actions = add(panel, 'div', '', 'sh-cmp-actions');
        const retry = add(actions, 'button', 'Try again', 'adv-btn');
        retry.type = 'button';
        retry.onclick = () => openComparison(comparePair.before, comparePair.after, { updateUrl: false, scroll: false });
      }
      return;
    }

    const d = compareData;
    const b = d.before;
    const a = d.after;
    const qs = Array.isArray(d.questions) ? d.questions : [];
    const held = d.heldout || { total: 0, before: 0, after: 0, gained: 0, lost: 0 };
    const visGained = qs.filter(q => q.after > q.before).length;
    const visLost = qs.filter(q => q.after < q.before).length;
    const gained = visGained + (Number(held.gained) || 0);
    const lost = visLost + (Number(held.lost) || 0);
    const diff = a.correct - b.correct;
    let lead;
    if (diff > 0) {
      lead = diff + ' more right: ' + gained + ' ' + (gained === 1 ? 'question' : 'questions') + ' gained, ' + lost + ' lost.';
    } else if (diff < 0) {
      lead = Math.abs(diff) + ' fewer right: ' + gained + ' ' + (gained === 1 ? 'question' : 'questions') + ' gained, ' + lost + ' lost.';
    } else if (gained > 0 || lost > 0) {
      lead = 'Same total score (' + a.correct + ' of ' + a.total + '): ' + gained + ' ' + (gained === 1 ? 'question' : 'questions') + ' gained, ' + lost + ' lost.';
    } else {
      lead = 'No change: every question scored the same (' + a.correct + ' of ' + a.total + ').';
    }
    add(titleWrap, 'p', friendlyTest(d.test) + ' · version ' + d.version, 'adv-small');
    add(panel, 'p', lead, 'sh-cmp-lead');

    if (held.total > 0) {
      const hDiff = (held.gained || 0) || (held.lost || 0)
        ? ' (' + held.gained + ' gained, ' + held.lost + ' lost)'
        : '';
      add(panel, 'p',
        'Includes ' + held.total + ' held-out ' + (held.total === 1 ? 'question' : 'questions') +
        ', ' + held.before + ' → ' + held.after + ' right' + hDiff + '. They cannot be named.',
        'sh-cmp-note');
    }

    if ((b.no_reply || 0) > 0 || (a.no_reply || 0) > 0) {
      add(panel, 'p',
        (b.no_reply || 0) + ' unanswered before, ' + (a.no_reply || 0) + ' after. An unanswered question is not the same as a wrong answer.',
        'sh-cmp-warn');
    }

    const sides = add(panel, 'div', '', 'sh-cmp-sides');
    for (const [label, side] of [['Before (older)', b], ['After (newer)', a]]) {
      const box = add(sides, 'div', '', 'sh-cmp-side');
      add(box, 'span', label, 'sh-cmp-side-label');
      add(box, 'strong', side.correct + ' of ' + side.total);
      const mName = friendlyModelText(side.model);
      const mTag = normModel(side.model);
      const mText = mName !== mTag ? mName + ' (' + mTag + ')' : mTag;
      add(box, 'small', mText);
      const dur = fmtDuration(side.seconds);
      add(box, 'small', formatDateLocal(side.created) + ' · ' + (dur || 'time not recorded'));
    }

    const setBlock = add(panel, 'div', '', 'sh-cmp-block');
    add(setBlock, 'h4', 'What differed in the settings');
    const changes = Array.isArray(d.changes) ? d.changes : [];
    if (!d.same_model) {
      add(setBlock, 'p', 'Two different models were compared, so the difference cannot be put down to settings alone.', 'sh-cmp-warn');
    }
    if (!changes.length) {
      add(setBlock, 'p', 'No recorded setting differences between these two runs.', 'sh-cmp-note');
    } else {
      const ul = add(setBlock, 'ul', '', 'sh-cmp-changes');
      for (const c of changes) add(ul, 'li', formatChange(c));
      if (changes.length >= 2) {
        add(setBlock, 'p', 'More than one setting changed, so the difference cannot be put down to one of them.', 'sh-cmp-warn');
      }
    }

    const cats = Array.isArray(d.categories) ? d.categories : [];
    if (cats.length) {
      const catBlock = add(panel, 'div', '', 'sh-cmp-block');
      add(catBlock, 'h4', 'By kind of question');
      // Equal scores can hide one question gained and another lost, so count the questions themselves.
      const moved = c => {
        const own = qs.filter(q => q.category === c.category);
        return { gained: own.filter(q => q.after > q.before).length, lost: own.filter(q => q.after < q.before).length };
      };
      const isMoved = c => { const m = moved(c); return c.after !== c.before || m.gained + m.lost > 0; };
      if (held.total > 0) add(catBlock, 'p', 'Held-out questions are not included here.', 'sh-cmp-note');
      const changedCats = cats
        .filter(isMoved)
        .sort((x, y) => Math.abs((y.after - y.before)) - Math.abs((x.after - x.before)) || String(x.category).localeCompare(String(y.category)));
      const sameCats = cats
        .filter(c => !isMoved(c))
        .sort((x, y) => String(x.category).localeCompare(String(y.category)));
      if (changedCats.length) {
        const ul = add(catBlock, 'ul', '', 'sh-cmp-cats');
        for (const c of changedCats) {
          const li = add(ul, 'li');
          add(li, 'span', formatCategory(c.category), 'sh-cmp-cat-name');
          const right = add(li, 'span', '', 'sh-cmp-cat-score');
          add(right, 'span', c.before + '/' + c.total + ' → ' + c.after + '/' + c.total);
          const { gained: won, lost: missed } = moved(c);
          if (won) add(right, 'span', won + ' gained', 'adv-badge').dataset.tone = 'pass';
          if (missed) add(right, 'span', missed + ' lost', 'adv-badge').dataset.tone = 'fail';
        }
      } else {
        add(catBlock, 'p', 'No question changed in any kind.', 'sh-cmp-note');
      }
      if (sameCats.length) {
        const fold = add(catBlock, 'details', '', 'adv-details sh-cmp-fold');
        add(fold, 'summary', 'Unchanged kinds (' + sameCats.length + ')');
        const body = add(fold, 'div', '', 'adv-details-body');
        const ul = add(body, 'ul', '', 'sh-cmp-cats');
        for (const c of sameCats) {
          const li = add(ul, 'li');
          add(li, 'span', formatCategory(c.category), 'sh-cmp-cat-name');
          add(li, 'span', c.before + '/' + c.total + ' → ' + c.after + '/' + c.total + ' (no change)', 'sh-cmp-cat-score');
        }
      }
    }

    const qBlock = add(panel, 'div', '', 'sh-cmp-block');
    add(qBlock, 'h4', 'Questions that changed');
    const flips = qs.filter(q => q.before !== q.after);
    if (!flips.length) {
      add(qBlock, 'p', 'No named questions changed between these two runs.', 'sh-cmp-note');
    } else {
      const anySingleRun = flips.some(q => (q.runs?.before?.of || 0) < 2 || (q.runs?.after?.of || 0) < 2);
      if (anySingleRun) {
        add(qBlock, 'p', 'One run of a setup is too few to tell whether a flip is steady or chance.', 'sh-cmp-note');
      }
      const steady = flips.filter(q => !isNoisyQuestion(q));
      const noisy = flips.filter(q => isNoisyQuestion(q));
      const ordered = [...steady, ...noisy];
      const ul = add(qBlock, 'ul', '', 'sh-cmp-qs');
      for (const q of ordered) {
        const li = add(ul, 'li');
        const top = add(li, 'div', '', 'sh-cmp-q-top');
        add(top, 'span', q.item_id + ' · ' + formatCategory(q.category), 'sh-cmp-q-id');
        const badges = add(top, 'div', '', 'sh-cmp-q-badges');
        if (isNoisyQuestion(q)) {
          const nb = add(badges, 'span', 'Varies from run to run', 'adv-badge');
          nb.dataset.tone = 'warn';
        }
        const dir = add(badges, 'span', q.after > q.before ? 'Gained' : 'Lost', 'adv-badge');
        dir.dataset.tone = q.after > q.before ? 'pass' : 'fail';
        const rb = q.runs?.before || { right: q.before, of: 1 };
        const ra = q.runs?.after || { right: q.after, of: 1 };
        const bits = ['right in ' + rb.right + ' of ' + rb.of + ' ' + (rb.of === 1 ? 'run' : 'runs') + ' before, ' + ra.right + ' of ' + ra.of + ' after'];
        if (q.before_no_reply) bits.push('unanswered before');
        if (q.after_no_reply) bits.push('unanswered after');
        add(li, 'span', bits.join(' · '), 'sh-cmp-q-meta');
      }
    }
    if (d.limitations) add(panel, 'p', d.limitations, 'sh-limitations');
  }
  async function openComparison(beforeId, afterId, { updateUrl = true, scroll = true, test = '' } = {}) {
    if (!beforeId || !afterId) return;
    const seq = ++compareSeq;
    comparePair = { before: beforeId, after: afterId };
    compareData = null;
    compareError = '';
    compareLoading = true;
    renderComparePanel();
    if (scroll) byId('sh-compare-panel')?.scrollIntoView({ block: 'nearest' });
    try {
      const qs = 'before=' + encodeURIComponent(beforeId) + '&after=' + encodeURIComponent(afterId);
      const res = await fetch('/api/score-history/compare?' + qs, { cache: 'no-store', headers: tokenHeaders() });
      let body = null;
      try { body = await res.json(); } catch (_) {}
      if (seq !== compareSeq) return;
      if (!res.ok) {
        compareLoading = false;
        compareError = res.status === 400
          ? 'That pair of runs cannot be compared: ' + (body?.error || 'run not found or incompatible') + '.'
          : 'Could not load the comparison right now. Check that Argos is running and try again.';
        renderComparePanel();
        return;
      }
      const tBefore = Date.parse(body?.before?.created || '');
      const tAfter = Date.parse(body?.after?.created || '');
      if (Number.isFinite(tBefore) && Number.isFinite(tAfter) && tBefore > tAfter) {
        await openComparison(afterId, beforeId, { updateUrl: true, scroll: false, test: body.test || test });
        return;
      }
      compareLoading = false;
      compareData = body;
      if (updateUrl) syncCompareUrl(body.before.run_id, body.after.run_id, body.test || test);
      renderComparePanel();
    } catch (_) {
      if (seq !== compareSeq) return;
      compareLoading = false;
      compareError = 'Could not load the comparison right now. Check that Argos is running and try again.';
      renderComparePanel();
    }
  }
  function updateChartSelection(line, focusDot) {
    const svg = byId('sh-chart');
    svg.querySelectorAll('.sh-point-btn').forEach(g => {
      const active = Number(g.dataset.index) === selectedPoint;
      g.setAttribute('tabindex', active ? '0' : '-1');
      g.setAttribute('aria-pressed', String(active));
      const dot = g.querySelector('.sh-dot');
      const ring = g.querySelector('.sh-dot-ring');
      if (dot) dot.setAttribute('fill', active ? '#f2b45a' : '#65d3c5');
      if (ring) {
        ring.setAttribute('opacity', active ? '1' : '0');
        ring.setAttribute('stroke', '#f2b45a');
      }
      if (active && focusDot) g.focus({ preventScroll: true });
    });
  }
  function selectPoint(line, idx, focusDot) {
    selectedPoint = Math.max(0, Math.min((line.points || []).length - 1, idx));
    renderPointDetail(line);
    updateChartSelection(line, focusDot);
  }
  function renderChart(line) {
    const scroll = byId('sh-chart-scroll');
    const svg = byId('sh-chart');
    svg.replaceChildren();
    const pts = line.points || [];
    const stretches = line.stretches || [];
    const n = pts.length;
    const total = Math.max(1, Number(line.total) || 1);
    const availW = Math.max(300, Math.floor(scroll.clientWidth - 14) || 680);
    lastRenderWidth = availW;
    const perRun = n > 60 ? 6 : n > 30 ? 11 : 0;
    const width = perRun ? Math.max(availW, n * perRun + 74) : availW;
    const height = 204;
    const padL = 42;
    const padR = 18;
    const padT = 46;
    const padB = 28;
    const plotW = Math.max(120, width - padL - padR);
    const plotH = height - padT - padB;
    const xAt = i => (n <= 1 ? padL + plotW / 2 : padL + (i / (n - 1)) * plotW);
    const yAt = v => padT + plotH - (Math.max(0, Math.min(total, Number(v) || 0)) / total) * plotH;

    svg.setAttribute('width', String(width));
    svg.setAttribute('height', String(height));
    svg.setAttribute('viewBox', '0 0 ' + width + ' ' + height);
    const labelSummary = friendlyTest(line.test) + ' score history: ' + n + ' runs, ' +
      stretches.length + ' ' + (stretches.length === 1 ? 'setup' : 'setups') +
      '. Latest run ' + (pts[n - 1]?.correct ?? 0) + ' of ' + line.total + '. The list below gives every setup and its scores.';
    svg.setAttribute('aria-label', labelSummary);
    svgNode(svg, 'desc', {}, labelSummary);

    // Y gridlines (4 crisp steps including 0 and total).
    const tickCount = 4;
    const seenTicks = new Set();
    for (let t = 0; t <= tickCount; t++) {
      const val = Math.round((total * t) / tickCount);
      if (seenTicks.has(val)) continue;
      seenTicks.add(val);
      const y = yAt(val);
      svgNode(svg, 'line', { x1: padL, y1: y, x2: padL + plotW, y2: y, stroke: t === 0 ? '#355066' : '#1b2f42', 'stroke-width': 1 });
      svgNode(svg, 'text', { x: padL - 8, y: y + 4, 'text-anchor': 'end', fill: '#a9bac9', 'font-size': 13 }, val);
    }

    // Light stretch bands + connecting lines within each stretch.
    stretches.forEach((s, si) => {
      const x1 = n <= 1 ? padL + plotW / 2 - 22 : xAt(s.first) - (s.first === 0 ? 4 : (xAt(s.first) - xAt(s.first - 1)) / 2);
      const x2 = n <= 1 ? padL + plotW / 2 + 22 : xAt(s.last) + (s.last === n - 1 ? 4 : (xAt(s.last + 1) - xAt(s.last)) / 2);
      const yTop = yAt(s.highest);
      const yBot = yAt(s.lowest);
      const fill = s.verdict === 'every-run-higher' ? 'rgba(101,211,197,0.16)'
        : s.verdict === 'every-run-lower' ? 'rgba(240,138,112,0.18)'
          : si % 2 ? 'rgba(148,184,212,0.10)' : 'rgba(148,184,212,0.05)';
      const stroke = s.verdict === 'every-run-higher' ? '#2c6f67'
        : s.verdict === 'every-run-lower' ? '#7b3e37' : '#2f4860';
      const bandTop = Math.min(yTop, yBot) - 6;
      const bandH = Math.max(12, Math.abs(yBot - yTop) + 12);
      svgNode(svg, 'rect', {
        x: x1.toFixed(1),
        y: Math.max(padT - 6, bandTop).toFixed(1),
        width: Math.max(4, x2 - x1).toFixed(1),
        height: bandH.toFixed(1),
        rx: 4,
        fill,
        stroke,
        'stroke-width': 1
      });
      if (s.last > s.first) {
        const coords = [];
        for (let i = s.first; i <= s.last; i++) coords.push(xAt(i).toFixed(1) + ',' + yAt(pts[i].correct).toFixed(1));
        svgNode(svg, 'polyline', {
          points: coords.join(' '),
          fill: 'none',
          stroke: '#587894',
          'stroke-width': n > 80 ? 1.2 : 1.8,
          'stroke-linejoin': 'round'
        });
      }
    });

    // Stretch boundary dashed lines and non-overlapping plain-word labels.
    const laneEnds = [0, 0];
    const placeLabel = (text, bx, titleText) => {
      const estW = text.length * 8.2 + 16;
      const tx = Math.min(padL + plotW - estW / 2, Math.max(padL + estW / 2, bx));
      const leftEdge = tx - estW / 2;
      for (let li = 0; li < laneEnds.length; li++) {
        if (leftEdge >= laneEnds[li]) {
          const g = svgNode(svg, 'g');
          svgNode(g, 'title', {}, titleText);
          svgNode(g, 'text', { x: tx.toFixed(1), y: li === 0 ? 18 : 37, 'text-anchor': 'middle', fill: '#ffd082', 'font-size': 13, 'font-weight': 600 }, text);
          laneEnds[li] = tx + estW / 2 + 10;
          return true;
        }
      }
      return false;
    };
    stretches.forEach((s, si) => {
      if (si === 0) return;
      const bx = (xAt(s.first - 1) + xAt(s.first)) / 2;
      svgNode(svg, 'line', { x1: bx.toFixed(1), y1: padT - 12, x2: bx.toFixed(1), y2: padT + plotH, stroke: '#f2b45a', 'stroke-width': 1.2, 'stroke-dasharray': '4 3', opacity: 0.78 });
      const changeTexts = (s.changes || []).map(formatChange);
      const fullText = 'Setup ' + (si + 1) + ': ' + changeTexts.join(' · ') + (changeTexts.length >= 2 ? ' (more than one)' : '');
      const shortText = changeTexts.length === 1 ? changeTexts[0] : changeTexts.length + ' changes';
      const fallback = 'S' + (si + 1);
      if (stretches.length <= 4 && availW >= 460) {
        if (!placeLabel(shortText, bx, fullText)) placeLabel(fallback, bx, fullText);
      } else {
        placeLabel(fallback, bx, fullText);
      }
    });

    // X axis labels (first, middle if wide, latest).
    if (n === 1) {
      svgNode(svg, 'text', { x: xAt(0).toFixed(1), y: height - 10, 'text-anchor': 'middle', fill: '#a9bac9', 'font-size': 13 }, 'Run 1');
      const dy = yAt(pts[0].correct) < padT + 28 ? 26 : -16;
      svgNode(svg, 'text', { x: xAt(0).toFixed(1), y: (yAt(pts[0].correct) + dy).toFixed(1), 'text-anchor': 'middle', fill: '#edf4fa', 'font-size': 13, 'font-weight': 600 }, pts[0].correct + '/' + line.total);
    } else {
      svgNode(svg, 'text', { x: padL, y: height - 10, 'text-anchor': 'start', fill: '#a9bac9', 'font-size': 13 }, 'Run 1');
      if (plotW >= 260 && n >= 6) {
        const mid = Math.floor((n - 1) / 2);
        svgNode(svg, 'text', { x: xAt(mid).toFixed(1), y: height - 10, 'text-anchor': 'middle', fill: '#a9bac9', 'font-size': 13 }, 'Run ' + (mid + 1));
      }
      svgNode(svg, 'text', { x: padL + plotW, y: height - 10, 'text-anchor': 'end', fill: '#a9bac9', 'font-size': 13 }, 'Run ' + n);
    }

    // Interactive run dots with roving tabindex.
    const dotR = n > 80 ? 3.2 : n > 30 ? 4.4 : 6;
    const hitR = n > 80 ? 6 : 12;
    pts.forEach((p, idx) => {
      const cx = xAt(idx).toFixed(1);
      const cy = yAt(p.correct).toFixed(1);
      const active = idx === selectedPoint;
      const g = svgNode(svg, 'g', {
        class: 'sh-point-btn',
        role: 'button',
        tabindex: active ? '0' : '-1',
        'aria-pressed': String(active),
        'aria-label': 'Run ' + (idx + 1) + ': ' + p.correct + ' of ' + line.total + ', ' + formatDateLocal(p.created),
        'data-index': idx
      });
      svgNode(g, 'title', {}, 'Run ' + (idx + 1) + ': ' + p.correct + ' of ' + line.total + ' · ' + formatDateLocal(p.created));
      svgNode(g, 'circle', { class: 'sh-dot-ring', cx, cy, r: dotR + 4.5, fill: 'none', stroke: '#f2b45a', 'stroke-width': 2.5, opacity: active ? 1 : 0 });
      svgNode(g, 'circle', { class: 'sh-dot', cx, cy, r: dotR, fill: active ? '#f2b45a' : '#65d3c5', stroke: '#070d15', 'stroke-width': 1 });
      svgNode(g, 'circle', { cx, cy, r: hitR, fill: 'transparent' });
      g.addEventListener('click', () => selectPoint(line, idx, false));
      g.addEventListener('mouseenter', () => selectPoint(line, idx, false));
      g.addEventListener('focus', () => selectPoint(line, idx, false));
      g.addEventListener('keydown', e => {
        if (e.key === 'ArrowLeft' || e.key === 'ArrowDown') { e.preventDefault(); selectPoint(line, idx - 1, true); }
        else if (e.key === 'ArrowRight' || e.key === 'ArrowUp') { e.preventDefault(); selectPoint(line, idx + 1, true); }
        else if (e.key === 'Home') { e.preventDefault(); selectPoint(line, 0, true); }
        else if (e.key === 'End') { e.preventDefault(); selectPoint(line, n - 1, true); }
        else if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); selectPoint(line, idx, false); }
      });
    });

    if (width > availW) {
      scroll.scrollLeft = scroll.scrollWidth;
    } else {
      scroll.scrollLeft = 0;
    }
  }
  function buildStretchItem(line, s, index) {
    const li = document.createElement('li');
    li.className = 'sh-stretch-row';
    li.dataset.verdict = s.verdict;
    const btn = add(li, 'button', '', 'sh-stretch-main');
    btn.type = 'button';
    const range = s.first === s.last ? 'Run ' + (s.first + 1) : 'Runs ' + (s.first + 1) + '–' + (s.last + 1);
    const runWord = s.runs === 1 ? '1 run' : s.runs + ' runs';
    const scoreText = s.lowest === s.highest
      ? s.lowest + '/' + line.total
      : s.lowest + '–' + s.highest + '/' + line.total;
    const changes = s.changes || [];

    const lineEl = add(btn, 'span', '', 'sh-stretch-line');
    add(lineEl, 'strong', 'Setup ' + (index + 1) + ' · ' + range + ' (' + runWord + ')', 'sh-stretch-title');
    add(lineEl, 'span', scoreText, 'sh-stretch-score');
    if (changes.length) {
      add(lineEl, 'span', changes.map(formatChange).join(' · '), 'sh-stretch-diff');
    }
    if (changes.length >= 2) {
      add(lineEl, 'span', 'More than one thing changed', 'sh-multi-note');
    }
    const badge = add(lineEl, 'span', VERDICT_TEXT[s.verdict] || s.verdict, 'adv-badge sh-stretch-verdict');
    const tone = VERDICT_TONE[s.verdict];
    if (tone) badge.dataset.tone = tone;

    const near = s.closest;
    if (near) {
      const scores = near.lowest === near.highest ? String(near.lowest) : near.lowest + '–' + near.highest;
      add(btn, 'span', 'Closest comparison: setup ' + (near.stretch + 1) + ', where only this differs: ' + formatChange(near.change) +
        '. It scored ' + scores + ' of ' + line.total + ' over ' + (near.runs === 1 ? '1 run' : near.runs + ' runs') +
        '. ' + (NEAR_TEXT[near.verdict] || VERDICT_TEXT[near.verdict] || near.verdict) + '.', 'sh-stretch-near');
    }
    btn.onclick = () => {
      selectPoint(line, s.last, false);
      byId('sh-chart-scroll').scrollIntoView({ block: 'nearest' });
    };
    if (index > 0 && (line.stretches || [])[index - 1]) {
      const prevPt = (line.points || [])[line.stretches[index - 1].last];
      const curPt = (line.points || [])[s.last];
      if (prevPt?.run_id && curPt?.run_id && prevPt.run_id !== curPt.run_id) {
        const cmpBtn = add(li, 'button', 'See what changed', 'adv-btn sh-stretch-cmp');
        cmpBtn.type = 'button';
        cmpBtn.onclick = () => openComparison(prevPt.run_id, curPt.run_id, {
          updateUrl: true, scroll: true, test: line.test
        });
      }
    }
    return li;
  }
  function renderStretches(line) {
    const newest = byId('sh-stretches');
    const fold = byId('sh-older-stretches-fold');
    const olderHost = byId('sh-older-stretches');
    newest.replaceChildren();
    olderHost.replaceChildren();
    const reversed = (line.stretches || []).map((s, i) => ({ s, i })).reverse();
    const head = reversed.slice(0, 3);
    const tail = reversed.slice(3);
    for (const item of head) newest.append(buildStretchItem(line, item.s, item.i));
    fold.hidden = !tail.length;
    if (tail.length) {
      setFold(fold, olderStretchesOpen);
      byId('sh-older-stretches-title').textContent = tail.length + ' older ' + (tail.length === 1 ? 'setup' : 'setups');
      const badgeWrap = byId('sh-older-stretches-badge');
      badgeWrap.replaceChildren();
      const higher = tail.filter(t => t.s.verdict === 'every-run-higher').length;
      const lower = tail.filter(t => t.s.verdict === 'every-run-lower').length;
      if (higher > 0) {
        const b = add(badgeWrap, 'span', higher + ' higher', 'adv-badge');
        b.dataset.tone = 'pass';
      }
      if (lower > 0) {
        const b = add(badgeWrap, 'span', lower + ' lower', 'adv-badge');
        b.dataset.tone = 'fail';
      }
      for (const item of tail) olderHost.append(buildStretchItem(line, item.s, item.i));
    }
  }
  // Choosing a row rebuilds the list. Keep the row where it was tapped, keep keyboard focus on it, and
  // on a desktop bring the start of the opened test into view when a low row was chosen.
  function keepRowInPlace(key, top) {
    const row = [...document.querySelectorAll('#sh-tests .sh-pick')].find(b => b.dataset.lineKey === key);
    if (!row) return;
    row.focus({ preventScroll: true });
    if (isPhoneLayout()) {
      window.scrollBy({ top: row.getBoundingClientRect().top - top, behavior: 'instant' });
      return;
    }
    const start = byId('sh-detail-slot').getBoundingClientRect().top;
    if (start < 0) window.scrollBy({ top: start - 12, behavior: 'instant' });
  }
  // After Back, or from a link on the phone, the open test can be far from what is on the screen.
  function revealSelected() {
    window.requestAnimationFrame(() => {
      const row = document.querySelector('#sh-tests .sh-pick[aria-pressed="true"]');
      if (!row) return;
      const target = isPhoneLayout() ? row : byId('sh-detail-slot');
      const top = target.getBoundingClientRect().top;
      if (top < 0 || top > window.innerHeight / 2) window.scrollBy({ top: top - 12, behavior: 'instant' });
    });
  }
  function buildPickerItem(line, showTagMeta) {
    const pts = line.points || [];
    const last = pts[pts.length - 1];
    const stretch = (line.stretches || [])[line.stretches.length - 1];
    const ordered = pointsOrdered(line);
    const wrap = document.createElement('div');
    wrap.className = 'sh-row-wrap';
    wrap.dataset.lineKey = lineKey(line);
    const btn = add(wrap, 'button', '', 'sh-pick' + (showTagMeta ? ' is-older' : ''));
    btn.type = 'button';
    btn.dataset.lineKey = lineKey(line);
    btn.setAttribute('aria-pressed', String(lineKey(line) === selectedKey));
    const nameCell = add(btn, 'span', '', 'sh-cell-test');
    add(nameCell, 'span', friendlyTest(line.test), 'sh-pick-name');
    const vKey = stretch ? stretch.verdict : '';
    const vWord = VERDICT_TEXT[vKey] || vKey || '—';
    const subBits = ['v' + line.version];
    if (showTagMeta && line.path === 'model-only') subBits.push('model-only');
    if (!ordered) subBits.push('last listed');
    subBits.push(line.runs === 1 ? '1 run' : line.runs + ' runs');
    if (/^every-run-/.test(vKey) && stretch.changes?.length >= 2) subBits.push(stretch.changes.length + ' things changed');
    const subLine = add(nameCell, 'span', '', 'sh-pick-sub');
    add(subLine, 'span', subBits.join(' · '), 'sh-pick-ver');
    const vBadge = add(subLine, 'span', vWord, 'sh-verdict-chip');
    if (VERDICT_TONE[vKey]) vBadge.dataset.tone = VERDICT_TONE[vKey];
    const scoreText = (last ? last.correct : 0) + '/' + line.total;
    add(btn, 'span', scoreText, 'sh-cell-score');
    const rangeText = !stretch ? '—'
      : stretch.runs === 1 ? scoreText + ' (1)'
        : (stretch.lowest === stretch.highest ? String(stretch.lowest) : stretch.lowest + '–' + stretch.highest) + '/' + line.total;
    add(btn, 'span', rangeText, 'sh-cell-range');
    const sparkCell = add(btn, 'span', '', 'sh-cell-spark');
    sparkCell.append(buildSparkline(line));
    const dateText = formatDateShort(last?.created);
    add(btn, 'span', dateText, 'sh-cell-date');
    const mobileSub = [
      vWord,
      !showTagMeta && /^every-run-/.test(vKey) && stretch.changes?.length >= 2 ? stretch.changes.length + ' things changed' : '',
      dateText !== '—' ? dateText : ''
    ].filter(Boolean).join(' · ');
    add(btn, 'span', mobileSub, 'sh-pick-mobile-meta');
    btn.onclick = () => {
      const nextKey = lineKey(line);
      missingTestName = '';
      const top = btn.getBoundingClientRect().top;
      if (isPhoneLayout() && nextKey === selectedKey) {
        leaveComparison();
        selectedKey = '';
        olderStretchesOpen = false;
        confirmingRun = false;
        lapError = '';
        const url = new URL(location.href);
        url.searchParams.delete('test');
        url.searchParams.delete('before');
        url.searchParams.delete('after');
        window.history.pushState({ test: '' }, '', url.pathname + url.search + url.hash);
        renderSelected();
        keepRowInPlace(nextKey, top);
        return;
      }
      if (nextKey !== selectedKey) {
        leaveComparison();
        selectedKey = nextKey;
        selectedPoint = Math.max(0, (line.points || []).length - 1);
        olderStretchesOpen = false;
        confirmingRun = false;
        lapError = '';
        if (!awaitingHistoryAfterRun) lapNotice = null;
        const url = new URL(location.href);
        url.searchParams.set('test', line.test);
        url.searchParams.delete('before');
        url.searchParams.delete('after');
        window.history.pushState({ test: line.test, key: nextKey }, '', url.pathname + url.search + url.hash);
        renderSelected();
        keepRowInPlace(nextKey, top);
      }
    };
    return wrap;
  }
  function renderPicker(current, older) {
    const improve = [];
    const top = [];
    for (const line of current) {
      const last = line.points?.[line.points.length - 1];
      const pct = last && line.total > 0 ? last.correct / line.total : 0;
      if (pct < 0.9) improve.push(line);
      else top.push(line);
    }
    // Lowest percentage first inside Room to improve; most recently run first inside Near the top.
    improve.sort((a, b) => {
      const al = a.points[a.points.length - 1], bl = b.points[b.points.length - 1];
      const ap = al.correct / Math.max(1, a.total), bp = bl.correct / Math.max(1, b.total);
      return ap - bp || timeMs(bl.created) - timeMs(al.created) || a.test.localeCompare(b.test);
    });
    top.sort((a, b) => {
      const al = a.points[a.points.length - 1], bl = b.points[b.points.length - 1];
      return timeMs(bl.created) - timeMs(al.created) || a.test.localeCompare(b.test);
    });
    const countEl = byId('sh-overview-count');
    if (countEl) countEl.textContent = countSummarySentence(current, improve.length, top.length);

    const impWrap = byId('sh-picker-improve');
    const impList = byId('sh-list-improve');
    impList.replaceChildren();
    impWrap.hidden = !improve.length;
    for (const line of improve) impList.append(buildPickerItem(line, false));

    const topWrap = byId('sh-picker-top');
    const topList = byId('sh-list-top');
    topList.replaceChildren();
    topWrap.hidden = !top.length;
    for (const line of top) topList.append(buildPickerItem(line, false));

    const olderFold = byId('sh-older-lines-fold');
    const olderList = byId('sh-older-lines');
    olderList.replaceChildren();
    olderFold.hidden = !older.length;
    if (older.length) {
      const selectedInOlder = older.some(line => lineKey(line) === selectedKey);
      setFold(olderFold, olderLinesOpen || selectedInOlder);
      byId('sh-older-lines-title').textContent = 'Older versions and model-only runs (' + older.length + ')';
      byId('sh-older-lines-badge').replaceChildren();
      for (const line of older) olderList.append(buildPickerItem(line, true));
    }
    return { improve, top };
  }
  function renderSelected() {
    const models = allModels();
    const missingEl = byId('sh-missing-note');
    if (!models.length) {
      byId('sh-model-wrap').hidden = true;
      byId('sh-overview-count').textContent = '0 tests saved.';
      byId('sh-headline').textContent = 'No completed test runs are saved yet.';
      byId('sh-subtitle').textContent = '';
      if (missingEl) missingEl.hidden = true;
      placeDetailPanel(null);
      showState(
        'No score history yet.',
        'Run a completed test to start tracking scores over time and comparing settings.',
        true
      );
      return;
    }
    if (!selectedModel || !models.includes(selectedModel)) selectedModel = resolveDefaultModel(models);
    if (initialTestParam) {
      const target = initialTestParam;
      initialTestParam = '';
      // The address names the test; history remembers which version and model of it was open.
      const exact = (historyData.lines || []).find(line => lineKey(line) === pendingKey && line.test.toLowerCase() === target);
      pendingKey = '';
      if (exact) {
        if (exact.model !== selectedModel) { selectedModel = exact.model; userPickedModel = true; }
      }
      const modelMatch = partitionLines(currentModelLines());
      const foundHere = exact || [...modelMatch.current, ...modelMatch.older].find(line => line.test.toLowerCase() === target);
      if (foundHere) {
        missingTestName = '';
        selectedKey = lineKey(foundHere);
        selectedPoint = Math.max(0, (foundHere.points || []).length - 1);
        // "Run it again" on Models opens the question here. Only the owner's answer starts a test.
        if (pendingAgain) {
          pendingAgain = false;
          confirmingRun = true;
          const address = new URL(location.href);
          address.searchParams.delete('again');
          history.replaceState(history.state, '', address);
        }
      } else {
        const foundAny = (historyData.lines || []).find(line => line.test.toLowerCase() === target);
        if (foundAny && !userPickedModel) {
          missingTestName = '';
          selectedModel = foundAny.model;
          userPickedModel = true; // Otherwise the next status update goes back to the chat model and closes this test.
          selectedKey = lineKey(foundAny);
          selectedPoint = Math.max(0, (foundAny.points || []).length - 1);
          if (pendingAgain) {
            pendingAgain = false;
            confirmingRun = true;
            const address = new URL(location.href);
            address.searchParams.delete('again');
            history.replaceState(history.state, '', address);
          }
        } else {
          missingTestName = target;
          selectedKey = '';
          pendingAgain = false;
        }
      }
    }
    if (missingEl) {
      missingEl.textContent = missingTestName ? 'No saved runs were found for "' + missingTestName + '".' : '';
      missingEl.hidden = !missingTestName;
    }
    renderModelMenu(models);
    const { current, older } = partitionLines(currentModelLines());
    const visibleAll = [...current, ...older];
    const panel = byId('sh-detail-panel');
    const focusedInside = panel.contains(document.activeElement) ? document.activeElement : null;
    byId('sh-detail-slot').append(panel);
    const orderedGroups = renderPicker(current, older);
    let active = selectedKey ? visibleAll.find(line => lineKey(line) === selectedKey) : null;
    if (!active) {
      if (!isPhoneLayout() && !hadInitialTestParam && !missingTestName) {
        active = orderedGroups.improve[0] || orderedGroups.top[0] || older[0] || null;
        if (active) {
          selectedKey = lineKey(active);
          selectedPoint = Math.max(0, (active.points || []).length - 1);
          olderStretchesOpen = false;
        }
      } else {
        selectedKey = '';
      }
    } else if (awaitingHistoryAfterRun) {
      selectedPoint = Math.max(0, (active.points || []).length - 1);
    }
    // Re-sync aria-pressed after auto-picking the first Room to improve row on desktop.
    document.querySelectorAll('#sh-tests .sh-pick').forEach(btn => {
      btn.setAttribute('aria-pressed', String(btn.dataset.lineKey === selectedKey));
    });
    byId('sh-state').hidden = true;
    byId('sh-layout').hidden = false;
    byId('sh-layout').classList.toggle('is-empty-detail', !active);
    const leftOut = historyData?.left_out || {};
    const bits = [];
    if (leftOut.incomplete) bits.push(leftOut.incomplete + ' incomplete');
    if (leftOut.other_question_set) bits.push(leftOut.other_question_set + ' with a different question set');
    if (leftOut.unreadable) bits.push(leftOut.unreadable + ' unreadable');
    byId('sh-left-out').textContent = bits.length ? 'Left out of score history: ' + bits.join(', ') + '.' : '';
    byId('sh-limitations').textContent = historyData?.limitations || '';
    placeDetailPanel(active);
    if (!active) {
      byId('sh-headline').textContent = '';
      byId('sh-subtitle').textContent = '';
      renderRunBar(null);
      return;
    }
    byId('sh-headline').textContent = headlineFor(active);
    const modelFriendly = friendlyModelText(active.model);
    const modelShort = normModel(active.model);
    const modelText = modelFriendly !== modelShort ? modelFriendly + ' (' + modelShort + ')' : modelShort;
    const capNote = active.runs > active.points.length ? ' · showing latest ' + active.points.length + ' of ' + active.runs + ' runs' : '';
    byId('sh-subtitle').textContent = modelText + ' · ' + (active.path === 'model-only' ? 'model-only' : 'assistant') + capNote;
    byId('sh-chart-title').textContent = friendlyTest(active.test);
    byId('sh-chart-meta').textContent = active.test + ' · version ' + active.version + ' · ' + active.total + ' questions · ' + (active.runs === 1 ? '1 run' : active.runs + ' runs');
    renderRunBar(active);
    renderChart(active);
    renderPointDetail(active);
    renderStretches(active);
    if (focusedInside?.isConnected && focusedInside !== document.activeElement) focusedInside.focus({ preventScroll: true });
  }
  async function loadHistory() {
    const reqId = ++histReqSeq;
    loadingHistory = true;
    try {
      const response = await fetch('/api/score-history', { cache: 'no-store', headers: tokenHeaders() });
      if (!response.ok) throw Error('Unavailable');
      const next = await response.json();
      if (reqId !== histReqSeq) return;
      if (!Array.isArray(next.lines)) throw Error('Invalid');
      // Read scroll position and focused row just before redrawing so scrolling during a fetch is never undone.
      const savedY = window.scrollY;
      const focusedLineKey = document.activeElement?.dataset?.lineKey || '';
      const firstLoad = !historyData;
      historyData = next;
      if (!userPickedModel) selectedModel = '';
      renderSelected();
      if (focusedLineKey) {
        const match = [...document.querySelectorAll('#sh-tests .sh-pick')].find(b => b.dataset.lineKey === focusedLineKey);
        if (match) match.focus({ preventScroll: true });
      }
      if (firstLoad && hadInitialTestParam && isPhoneLayout()) revealSelected();
      else window.scrollTo({ top: savedY, behavior: 'instant' });
      if (pendingCompare) {
        const req = pendingCompare;
        pendingCompare = null;
        openComparison(req.before, req.after, { updateUrl: false, scroll: false });
      }
    } catch {
      if (reqId !== histReqSeq) return;
      if (historyData?.lines?.length) {
        const note = byId('sh-missing-note');
        note.textContent = 'Could not refresh the scores. These are the ones loaded before.';
        note.hidden = false;
        return;
      }
      historyData = null;
      byId('sh-overview-count').textContent = 'Score history could not be loaded.';
      byId('sh-headline').textContent = '';
      byId('sh-subtitle').textContent = '';
      byId('sh-left-out').textContent = '';
      byId('sh-limitations').textContent = '';
      placeDetailPanel(null);
      showState(
        'Could not load score history.',
        'Check that Argos is running and try again.',
        true
      );
    } finally {
      if (reqId === histReqSeq) loadingHistory = false;
    }
  }
  window.addEventListener('popstate', () => {
    if (!historyData?.lines) return;
    const q = new URLSearchParams(location.search);
    const testName = (q.get('test') || '').trim().toLowerCase();
    leaveComparison();
    confirmingRun = false;
    olderStretchesOpen = false;
    if (!testName) {
      selectedKey = '';
      missingTestName = '';
      hadInitialTestParam = false;
      renderSelected();
      return;
    }
    initialTestParam = testName;
    pendingKey = window.history.state?.key || '';
    hadInitialTestParam = true;
    renderSelected();
    revealSelected();
  });
  window.matchMedia('(max-width: 960px)').addEventListener('change', () => {
    if (!historyData || byId('sh-layout').hidden) return;
    renderSelected();
  });
  byId('sh-model').addEventListener('change', e => {
    leaveComparison();
    userPickedModel = true;
    selectedModel = e.target.value;
    selectedKey = '';
    missingTestName = '';
    hadInitialTestParam = false;
    // The test in the address belonged to the other model.
    const address = new URL(location.href);
    address.searchParams.delete('test');
    window.history.replaceState(null, '', address.pathname + address.search + address.hash);
    olderLinesOpen = false;
    olderStretchesOpen = false;
    confirmingRun = false;
    lapError = '';
    lapNotice = null;
    renderSelected();
  });
  byId('sh-refresh').addEventListener('click', loadHistory);
  byId('sh-older-lines-fold').addEventListener('toggle', e => {
    if (e.target.dataset.syncing) { delete e.target.dataset.syncing; return; }
    olderLinesOpen = e.target.open;
  });
  byId('sh-older-stretches-fold').addEventListener('toggle', e => {
    if (e.target.dataset.syncing) { delete e.target.dataset.syncing; return; }
    olderStretchesOpen = e.target.open;
  });
  window.addEventListener('argos-activity', () => {
    if (!historyData) return;
    if (!userPickedModel) {
      const nextModel = resolveDefaultModel(allModels());
      if (nextModel && nextModel !== selectedModel) {
        selectedModel = nextModel;
        selectedKey = '';
        renderSelected();
        return;
      }
    }
    renderRunBar(activeLine());
  });
  if (typeof ResizeObserver === 'function') {
    const ro = new ResizeObserver(() => {
      if (!historyData || byId('sh-layout').hidden) return;
      const w = Math.floor(byId('sh-chart-scroll').clientWidth - 14);
      if (w >= 280 && Math.abs(w - lastRenderWidth) >= 24) {
        const active = currentModelLines().find(line => lineKey(line) === selectedKey);
        if (active) renderChart(active);
      }
    });
    ro.observe(byId('sh-chart-scroll'));
  }
  loadHistory();
  checkActiveLap();
}
})();
