#!/usr/bin/env python3
"""Build the original, abbreviated college-admission style Proctor forms.

All passages, questions, choices and keys below were written for Argos. No
official SAT question or passage is copied, paraphrased or used as a template.
"""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'runtime/argoslive/data'
CARTRIDGE_ID = 'college-admission-style'
VERSION = '1.0.0'
TITLE = 'College-admission style short form'
MODELLED_ON = ('Abbreviated Digital SAT public structure: Reading and Writing followed by Math, '
               'two 5-item modules per section, with a raw-score route to an easier or harder second module. '
               'Module limits use the published per-question pace; the short form omits the intermission.')
DISCLAIMER = ('Original Argos short form only. It is not the SAT and is not affiliated with or endorsed by '
              'College Board. It is uncalibrated, reports raw counts only, and cannot predict an official score.')


def mcq(section, skill, console, family, code, prompt, choices, correct, correct_reason, wrong):
    return {'domain': section, 'skill': skill, 'console': console, 'family': family, 'code': code,
            'prompt': prompt, 'response_type': 'mcq_single', 'choices': choices, 'correct': correct,
            'correct_reason': correct_reason, 'wrong': wrong}


def numeric(skill, prompt, correct, correct_reason, wrong_reason):
    return {'domain': 'math', 'skill': skill, 'console': 'arithmetic', 'family': 'budget-calculation',
            'code': 'calc.stage-dropped', 'prompt': prompt, 'response_type': 'numeric_grid',
            'choices': {}, 'correct': str(correct), 'correct_reason': correct_reason,
            'wrong_reason': wrong_reason}


FORMS = {
    'practice': {
        'rw1': [
            mcq('reading_writing', 'Information and Ideas', 'evidence', 'altered-record', 'evidence.unsupported',
                'At Juniper Museum, historic maps were moved to a vault in 2022. A public digital catalog launched the next year. Map requests rose 42%, while in-person viewing hours stayed constant. Which conclusion is best supported?',
                {'A': 'The maps became more durable after being moved.', 'B': 'Visitors stopped requesting physical maps.', 'C': 'The catalog increased access without increasing in-person exposure.', 'D': 'Map requests rose because viewing hours increased.'}, 'C',
                'Requests rose while in-person hours stayed constant after the catalog launched.',
                {'A': 'Durability was not measured.', 'B': 'Requests increased rather than stopped.', 'D': 'Viewing hours stayed constant.'}),
            mcq('reading_writing', 'Craft and Structure', 'context', 'long-pass-log', 'context.dropped',
                'After two field seasons, Rao called her estimate tentative: the sample covered only two valleys, and a third survey might change the result. What does “tentative” mean here?',
                {'A': 'Provisional', 'B': 'Widely accepted', 'C': 'Unrelated', 'D': 'Precisely measured'}, 'A',
                'Rao says later evidence may change the estimate.',
                {'B': 'The statement is not described as accepted.', 'C': 'The estimate concerns the survey.', 'D': 'The estimate is explicitly subject to change.'}),
            mcq('reading_writing', 'Standard English Conventions', 'following', 'strict-procedure', 'format.constraint',
                'Choose the verb that completes the sentence correctly: “The collection of field notes, along with three maps, ___ in the archive.”',
                {'A': 'are stored', 'B': 'were stored', 'C': 'have been stored', 'D': 'is stored'}, 'D',
                'The singular subject is “collection”; the intervening phrase does not change its number.',
                {'A': 'The subject is singular.', 'B': 'The past-tense plural verb disagrees with “collection.”', 'C': 'The plural auxiliary disagrees with “collection.”'}),
            mcq('reading_writing', 'Expression of Ideas', 'context', 'long-pass-log', 'context.dropped',
                'The irrigation system began operating in June. The team collected its soil samples in April. ___, irrigation cannot explain the moisture differences in those samples. Which choice completes the passage logically?',
                {'A': 'For example', 'B': 'Therefore', 'C': 'Meanwhile', 'D': 'In contrast'}, 'B',
                'The April collection date supports the conclusion that later irrigation did not cause the measured differences.',
                {'A': 'No example follows.', 'C': 'The sentence states a consequence, not simultaneous events.', 'D': 'No opposing comparison is introduced.'}),
            mcq('reading_writing', 'Information and Ideas', 'evidence', 'altered-record', 'evidence.unsupported',
                'In a trial, planted rain-garden blocks produced an average of 14 liters of runoff after a storm; nearby unplanted blocks produced 29 liters. Which statement best summarizes the evidence?',
                {'A': 'Every planted block produced no runoff.', 'B': 'Unplanted blocks produced exactly twice as much runoff.', 'C': 'Planted blocks produced 15 fewer liters on average.', 'D': 'Rain gardens reduced runoff in every city.'}, 'C',
                'The reported averages differ by 29 minus 14, or 15 liters.',
                {'A': 'The planted-block average is 14 liters, not zero.', 'B': 'Twenty-nine is not exactly twice fourteen.', 'D': 'The trial reports blocks at one site, not every city.'}),
        ],
        'rw_easy': [
            mcq('reading_writing', 'Information and Ideas', 'evidence', 'altered-record', 'evidence.unsupported',
                'A city doubled the evening frequency of its Route 8 shuttle. Evening ridership rose from 180 to 260 rides per week; daytime ridership was unchanged. Which inference is supported?',
                {'A': 'The service change coincided with higher evening ridership.', 'B': 'The change caused daytime ridership to fall.', 'C': 'Every evening rider used the shuttle twice.', 'D': 'The route carried more than 260 riders each evening.'}, 'A',
                'The reported weekly evening count increased after frequency doubled.',
                {'B': 'Daytime ridership was unchanged.', 'C': 'The counts do not track individual riders.', 'D': 'The figure is a weekly count, not a nightly count.'}),
            mcq('reading_writing', 'Craft and Structure', 'context', 'long-pass-log', 'context.dropped',
                'The archive’s records are sparse: only three of the twelve towns kept diaries for the full decade. What does “sparse” mean?',
                {'A': 'Carefully organized', 'B': 'Limited in amount', 'C': 'Recently corrected', 'D': 'Difficult to translate'}, 'B',
                'The sentence explains that records exist for few towns.',
                {'A': 'Organization is not discussed.', 'C': 'No corrections are mentioned.', 'D': 'The limitation is missing records, not translation.'}),
            mcq('reading_writing', 'Expression of Ideas', 'context', 'long-pass-log', 'context.dropped',
                'The new prototype weighed 18% less than the old one. ___, its battery lasted only half as long. Which transition best signals the relationship?',
                {'A': 'For instance', 'B': 'Similarly', 'C': 'However', 'D': 'Consequently'}, 'C',
                'The lighter weight is a benefit contrasted with shorter battery life.',
                {'A': 'A specific example does not follow.', 'B': 'The two results differ in value.', 'D': 'The passage does not say reduced weight caused the shorter battery life.'}),
            mcq('reading_writing', 'Standard English Conventions', 'following', 'strict-procedure', 'format.constraint',
                'Choose the verb that completes the sentence correctly: “The tools that the lab purchased last year ___ still under warranty.”',
                {'A': 'is', 'B': 'was', 'C': 'are', 'D': 'has been'}, 'C',
                '“Tools” is plural, so the present-tense verb is “are.”',
                {'A': 'The plural subject does not take “is.”', 'B': 'The plural subject does not take “was.”', 'D': '“Has” is singular.'}),
            mcq('reading_writing', 'Expression of Ideas', 'evidence', 'altered-record', 'evidence.unsupported',
                'A writer’s notes say: the novel is set in 1890; it includes excerpts from a ship captain’s diary; it describes coastal trade. Which sentence best combines the notes?',
                {'A': 'A ship captain wrote a novel in 1890 about diaries.', 'B': 'Set in 1890, the novel uses excerpts from a captain’s diary to portray coastal trade.', 'C': 'Coastal trade ended in 1890, according to a captain.', 'D': 'The novel’s author was a ship captain who traded diaries.'}, 'B',
                'This option preserves all three notes without adding a claim.',
                {'A': 'The notes do not say the captain wrote the novel.', 'C': 'No end date for trade is given.', 'D': 'The notes do not identify the author as a captain.'}),
        ],
        'rw_hard': [
            mcq('reading_writing', 'Information and Ideas', 'evidence', 'altered-record', 'evidence.unsupported',
                'Study 1 found that plots with more shade had cooler afternoon soil. Study 2 found that shaded plots also retained more moisture, but sampled only one season. Which conclusion best reconciles the studies?',
                {'A': 'Shade is proven to cool soil in every climate.', 'B': 'Moisture alone explains every temperature difference.', 'C': 'The studies observed cooler soil with shade, but do not isolate the cause across seasons.', 'D': 'The studies contradict one another.'}, 'C',
                'Both report an association, and the second study’s design limits causal claims.',
                {'A': 'The evidence covers few settings.', 'B': 'No study isolates moisture as the sole cause.', 'D': 'Both report cooler soil in shaded plots.'}),
            mcq('reading_writing', 'Craft and Structure', 'context', 'long-pass-log', 'context.dropped',
                'Mendez qualified her claim, noting that it applied only to large seeds grown in dry soil. What does “qualified” mean?',
                {'A': 'Restricted or made more precise', 'B': 'Repeated without change', 'C': 'Rejected as false', 'D': 'Published anonymously'}, 'A',
                'Mendez states limits on where the claim applies.',
                {'B': 'The claim is narrowed.', 'C': 'Mendez still makes the claim within stated limits.', 'D': 'Publication details are not mentioned.'}),
            mcq('reading_writing', 'Expression of Ideas', 'context', 'long-pass-log', 'context.dropped',
                'The sensor was designed for dry climates. ___, crews used it in the humid delta after sealing its vents. Which transition best fits?',
                {'A': 'As a result', 'B': 'Even so', 'C': 'For example', 'D': 'In the same way'}, 'B',
                'Use in a humid region contrasts with the sensor’s intended environment.',
                {'A': 'The passage does not state a causal result.', 'C': 'The sentence gives a contrast, not an example of dry use.', 'D': 'The conditions are different.'}),
            mcq('reading_writing', 'Standard English Conventions', 'following', 'strict-procedure', 'format.constraint',
                'Choose the verb that completes the sentence correctly: “Neither the interns nor the supervisor ___ the labels before printing.”',
                {'A': 'check', 'B': 'have checked', 'C': 'were checking', 'D': 'checks'}, 'D',
                'With “neither/nor,” the verb agrees with the nearer singular subject “supervisor.”',
                {'A': 'The nearer subject is singular.', 'B': 'The plural auxiliary disagrees with “supervisor.”', 'C': 'The plural verb disagrees with “supervisor.”'}),
            mcq('reading_writing', 'Information and Ideas', 'evidence', 'altered-record', 'evidence.unsupported',
                'In a survey, 16 of 20 readers under age 30 chose audio editions; 20 of 40 readers age 30 or older chose audio. Which comparison is supported?',
                {'A': 'Older readers were twice as likely to choose audio.', 'B': 'A greater share of younger readers chose audio.', 'C': 'Exactly 16 older readers chose print.', 'D': 'Most readers in both groups chose print.'}, 'B',
                'The younger group’s audio share is 80%; the older group’s is 50%.',
                {'A': 'The younger, not older, share is higher.', 'C': 'The older group’s print count is not specified.', 'D': 'Audio was the majority choice for younger readers.'}),
        ],
        'math1': [
            mcq('math', 'Algebra', 'arithmetic', 'budget-calculation', 'calc.stage-dropped',
                'If 4x + 7 = 31, what is the value of x?',
                {'A': '4', 'B': '5', 'C': '6', 'D': '8'}, 'C',
                'Subtract 7 to get 4x = 24, then divide by 4.',
                {'A': 'This does not satisfy 4x = 24.', 'B': 'This does not satisfy 4x = 24.', 'D': 'This does not satisfy 4x = 24.'}),
            mcq('math', 'Algebra', 'arithmetic', 'budget-calculation', 'calc.stage-dropped',
                'A function is defined by f(n) = 3n + 8. What is f(5)?',
                {'A': '15', 'B': '18', 'C': '23', 'D': '40'}, 'C',
                'Substitute 5: 3(5) + 8 = 23.',
                {'A': 'This omits the added 8.', 'B': 'This uses an incorrect multiplication or addition.', 'D': 'This multiplies 8 by 5 instead of using the function.'}),
            mcq('math', 'Problem-Solving and Data Analysis', 'arithmetic', 'budget-calculation', 'calc.stage-dropped',
                'A box contains 12 blue badges and 8 red badges. If one badge is selected at random, what is the probability it is blue?',
                {'A': '2/5', 'B': '3/5', 'C': '3/8', 'D': '5/3'}, 'B',
                'There are 20 badges total, and 12/20 simplifies to 3/5.',
                {'A': 'This uses the red count as the numerator.', 'C': 'The denominator omits some badges.', 'D': 'A probability cannot exceed 1.'}),
            mcq('math', 'Geometry and Trigonometry', 'arithmetic', 'budget-calculation', 'calc.stage-dropped',
                'A rectangle has perimeter 38 units and length 12 units. What is its area?',
                {'A': '72', 'B': '84', 'C': '108', 'D': '228'}, 'B',
                'The width is 7 because 2(12 + w) = 38; area is 12 × 7 = 84.',
                {'A': 'This uses an incorrect width.', 'C': 'This does not apply the perimeter equation.', 'D': 'This multiplies the perimeter by the length.'}),
            numeric('Algebra', 'Solve (3/4)x = 18. Enter the value of x.', '24',
                    'Multiply both sides by 4/3.', 'The coefficient 3/4 must be inverted when isolating x.'),
        ],
        'math_easy': [
            mcq('math', 'Algebra', 'arithmetic', 'budget-calculation', 'calc.stage-dropped',
                'The equations x + y = 14 and x − y = 4 describe a pair of numbers. What is x?',
                {'A': '5', 'B': '7', 'C': '9', 'D': '10'}, 'C',
                'Adding the equations gives 2x = 18, so x = 9.',
                {'A': 'This does not satisfy both equations.', 'B': 'This is half the sum, not x.', 'D': 'This does not satisfy x − y = 4 and x + y = 14.'}),
            mcq('math', 'Advanced Math', 'arithmetic', 'budget-calculation', 'calc.stage-dropped',
                'The polynomial x² − 7x + 12 factors as (x − 3)(x − 4). What is the sum of its zeros?',
                {'A': '1', 'B': '7', 'C': '12', 'D': '−7'}, 'B',
                'The zeros are 3 and 4, whose sum is 7.',
                {'A': 'This subtracts the zeros.', 'C': 'This multiplies the zeros.', 'D': 'The sum is positive.'}),
            mcq('math', 'Problem-Solving and Data Analysis', 'arithmetic', 'budget-calculation', 'calc.stage-dropped',
                'The mean of 6, 8, 9, and x is 9. What is x?',
                {'A': '9', 'B': '11', 'C': '13', 'D': '15'}, 'C',
                'A mean of 9 across four values requires a sum of 36; x = 36 − 23 = 13.',
                {'A': 'This makes the total 32, whose mean is 8.', 'B': 'This makes the total 34.', 'D': 'This makes the total 38.'}),
            mcq('math', 'Geometry and Trigonometry', 'arithmetic', 'budget-calculation', 'calc.stage-dropped',
                'A right triangle has legs of lengths 5 and 12. What is the length of its hypotenuse?',
                {'A': '13', 'B': '15', 'C': '17', 'D': '60'}, 'A',
                'By the Pythagorean theorem, the hypotenuse is √(25 + 144) = 13.',
                {'B': 'The square root of 169 is 13.', 'C': 'This is not √169.', 'D': 'This multiplies the leg lengths.'}),
            numeric('Problem-Solving and Data Analysis', 'What is 15% of 80?', '12',
                    'Compute 0.15 × 80.', 'Convert 15% to 0.15 before multiplying by 80.'),
        ],
        'math_hard': [
            mcq('math', 'Algebra', 'arithmetic', 'budget-calculation', 'calc.stage-dropped',
                'The equations 2x + 3y = 31 and x − y = 3 have a solution (x, y). What is x + y?',
                {'A': '8', 'B': '10', 'C': '13', 'D': '18'}, 'C',
                'Substitute x = y + 3: 5y + 6 = 31, so y = 5 and x = 8; x + y = 13.',
                {'A': 'This is x alone.', 'B': 'This is not the sum of the solved values.', 'D': 'This doubles the requested sum and then adds extra.'}),
            mcq('math', 'Advanced Math', 'arithmetic', 'budget-calculation', 'calc.stage-dropped',
                'For what value of x is 2^(x + 1) = 64?',
                {'A': '4', 'B': '5', 'C': '6', 'D': '7'}, 'B',
                'Since 64 = 2⁶, x + 1 = 6 and x = 5.',
                {'A': 'This gives an exponent of 5.', 'C': 'This forgets the +1.', 'D': 'This gives an exponent of 8.'}),
            mcq('math', 'Algebra', 'arithmetic', 'budget-calculation', 'calc.stage-dropped',
                'A line has equation y = mx + 4 and passes through (6, 22). What is m?',
                {'A': '2', 'B': '3', 'C': '4', 'D': '11/3'}, 'B',
                'Substitution gives 22 = 6m + 4, so m = 3.',
                {'A': 'This does not satisfy 22 = 6m + 4.', 'C': 'This does not satisfy the point.', 'D': 'This forgets to subtract the intercept first.'}),
            mcq('math', 'Geometry and Trigonometry', 'arithmetic', 'budget-calculation', 'calc.stage-dropped',
                'Two similar triangles have corresponding sides 8 and 12. If the smaller triangle has a corresponding height of 5, what is the larger triangle’s height?',
                {'A': '6', 'B': '7.5', 'C': '9', 'D': '15'}, 'B',
                'The scale factor is 12/8 = 1.5, so the larger height is 5 × 1.5 = 7.5.',
                {'A': 'This applies the wrong scale factor.', 'C': 'This uses 1.8 instead of 1.5.', 'D': 'This multiplies the smaller height by the side length.'}),
            numeric('Problem-Solving and Data Analysis', 'Thirty percent of n is 18. What is n?', '60',
                    'Solve 0.30n = 18.', 'Divide 18 by 0.30 to recover the whole amount.'),
        ],
    },
    'sealed': {
        'rw1': [
            mcq('reading_writing', 'Information and Ideas', 'evidence', 'altered-record', 'evidence.unsupported',
                'A lake authority installed three tide gauges in 2021. By 2024, the gauges had recorded similar high-water peaks, but the number of days above the alert level differed by shoreline. Which conclusion is best supported?',
                {'A': 'All shorelines experienced the same number of alert days.', 'B': 'The gauges recorded similar peak levels but different durations above the alert threshold.', 'C': 'The gauges were installed to prevent flooding.', 'D': 'High-water peaks became lower after installation.'}, 'B',
                'The passage distinguishes similar peaks from differing alert-day counts.',
                {'A': 'The alert-day counts differed.', 'C': 'No preventive effect is reported.', 'D': 'The peaks are described as similar.'}),
            mcq('reading_writing', 'Craft and Structure', 'context', 'long-pass-log', 'context.dropped',
                'The new coating may mitigate corrosion: in a six-month trial, coated bolts rusted less than untreated bolts. What does “mitigate” mean?',
                {'A': 'Measure precisely', 'B': 'Cause immediately', 'C': 'Reduce the severity of', 'D': 'Hide completely'}, 'C',
                'The coating is associated with less rust, so it may reduce corrosion.',
                {'A': 'The coating changes corrosion rather than measuring it.', 'B': 'The coating is not described as causing corrosion.', 'D': 'Rust was reduced, not said to be invisible.'}),
            mcq('reading_writing', 'Expression of Ideas', 'context', 'long-pass-log', 'context.dropped',
                'The first orchard yielded more fruit in the second year. ___, the trees had received additional water during that year. Which transition best introduces a relevant qualification?',
                {'A': 'For example', 'B': 'Likewise', 'C': 'In addition', 'D': 'However'}, 'D',
                'The extra water qualifies a simple comparison between years.',
                {'A': 'No example follows.', 'B': 'The next fact limits rather than mirrors the result.', 'C': 'The next fact complicates the conclusion.'}),
            mcq('reading_writing', 'Standard English Conventions', 'following', 'strict-procedure', 'format.constraint',
                'Choose the verb that completes the sentence correctly: “The set of measurements from the three sites ___ consistent.”',
                {'A': 'are', 'B': 'were', 'C': 'have been', 'D': 'is'}, 'D',
                '“Set” is the singular subject.',
                {'A': 'The subject is singular.', 'B': 'The plural verb disagrees with “set.”', 'C': 'The plural auxiliary disagrees with “set.”'}),
            mcq('reading_writing', 'Information and Ideas', 'evidence', 'altered-record', 'evidence.unsupported',
                'In a poll of 200 visitors, 120 preferred guided tours and 80 preferred self-guided visits. Which statement is supported?',
                {'A': 'Guided tours were preferred by 60% of respondents.', 'B': 'Every visitor preferred a tour.', 'C': 'Self-guided visits were preferred by 120 people.', 'D': 'The poll proves guided tours are more educational.'}, 'A',
                '120 divided by 200 equals 60%.',
                {'B': 'The poll reports two different preferences.', 'C': 'The self-guided count is 80.', 'D': 'The poll asks preference, not educational value.'}),
        ],
        'rw_easy': [
            mcq('reading_writing', 'Information and Ideas', 'evidence', 'altered-record', 'evidence.unsupported',
                'A bird survey recorded 14 nests along a restored stream and 9 along an unrestored stream. The survey covered one spring. Which statement is best supported?',
                {'A': 'Restoration may be associated with more nests in this survey.', 'B': 'Restoration always increases every bird population.', 'C': 'The restored stream has exactly five more bird species.', 'D': 'The streams had identical habitat conditions.'}, 'A',
                'The survey counted five more nests along the restored stream, but only for one spring.',
                {'B': 'One survey cannot establish an always-effect.', 'C': 'The count is nests, not species.', 'D': 'No habitat comparison is given.'}),
            mcq('reading_writing', 'Craft and Structure', 'context', 'long-pass-log', 'context.dropped',
                'The two stations are adjacent, sharing a fence but serving different neighborhoods. What does “adjacent” mean?',
                {'A': 'Far apart', 'B': 'Next to each other', 'C': 'Recently renovated', 'D': 'Owned jointly'}, 'B',
                'The shared fence indicates the stations are next to one another.',
                {'A': 'A shared fence signals proximity.', 'C': 'Renovation is not mentioned.', 'D': 'The sentence says they serve different areas.'}),
            mcq('reading_writing', 'Expression of Ideas', 'context', 'long-pass-log', 'context.dropped',
                'The workshop offers free repairs each Saturday. ___, volunteers replaced 31 bicycle tires last month. Which transition best introduces a specific instance?',
                {'A': 'Nevertheless', 'B': 'Similarly', 'C': 'For example', 'D': 'Instead'}, 'C',
                'The tire repairs are a concrete example of the workshop’s service.',
                {'A': 'The sentence does not contrast with the service.', 'B': 'The count illustrates the first sentence.', 'D': 'The repairs are not presented as an alternative.'}),
            mcq('reading_writing', 'Standard English Conventions', 'following', 'strict-procedure', 'format.constraint',
                'Choose the verb that completes the sentence correctly: “A group of volunteers ___ the shoreline markers each fall.”',
                {'A': 'inspect', 'B': 'inspects', 'C': 'were inspecting', 'D': 'have inspected'}, 'B',
                '“Group” is a singular collective noun in this sentence.',
                {'A': 'The subject is singular.', 'C': 'The plural verb disagrees with “group.”', 'D': 'The plural auxiliary disagrees with “group.”'}),
            mcq('reading_writing', 'Expression of Ideas', 'evidence', 'altered-record', 'evidence.unsupported',
                'A report’s notes say: residents designed the walking map; it marks 12 water fountains; it was printed in three languages. Which sentence best combines the notes?',
                {'A': 'Residents designed a multilingual walking map marking 12 water fountains.', 'B': 'Twelve residents printed a map in three languages.', 'C': 'The fountains designed a walking map for residents.', 'D': 'The map lists three fountains in twelve languages.'}, 'A',
                'This preserves the designer, fountain count, and language count.',
                {'B': 'The notes say 12 fountains, not 12 residents.', 'C': 'The fountains did not design the map.', 'D': 'The two counts are reversed.'}),
        ],
        'rw_hard': [
            mcq('reading_writing', 'Information and Ideas', 'evidence', 'altered-record', 'evidence.unsupported',
                'A team found that older stone bridges had thicker arches than newer bridges. A second team noted that the older bridges also carried lighter traffic. Which conclusion is most defensible?',
                {'A': 'Bridge age alone determines arch thickness.', 'B': 'The observation is real, but age cannot be isolated from traffic load using these comparisons.', 'C': 'Newer bridges are unsafe.', 'D': 'The teams reached opposite findings.'}, 'B',
                'The second factor is a plausible confound, so the comparison does not isolate age.',
                {'A': 'Traffic load varies with age in the comparison.', 'C': 'No safety measure is reported.', 'D': 'The observations are compatible.'}),
            mcq('reading_writing', 'Craft and Structure', 'context', 'long-pass-log', 'context.dropped',
                'The curator reconciled two catalog entries by matching their dates and dimensions. What does “reconciled” mean?',
                {'A': 'Brought into agreement', 'B': 'Removed from the archive', 'C': 'Translated into another language', 'D': 'Declared unreliable'}, 'A',
                'Matching the entries resolves their apparent difference.',
                {'B': 'The entries remain in the catalog.', 'C': 'No translation occurs.', 'D': 'The curator resolves, rather than dismisses, them.'}),
            mcq('reading_writing', 'Expression of Ideas', 'context', 'long-pass-log', 'context.dropped',
                'The map was designed for dry-season travel. ___, local guides used it during the rainy season after adding flood markers. Which transition best fits?',
                {'A': 'Consequently', 'B': 'For instance', 'C': 'Likewise', 'D': 'Nevertheless'}, 'D',
                'The rainy-season use contrasts with the map’s original purpose.',
                {'A': 'The passage does not show that dry-season design caused use.', 'B': 'The next clause is a contrast, not an example of dry-season travel.', 'C': 'The conditions differ.'}),
            mcq('reading_writing', 'Standard English Conventions', 'following', 'strict-procedure', 'format.constraint',
                'Choose the verb that completes the sentence correctly: “Each of the three proposals, including the one revised yesterday, ___ a distinct budget.”',
                {'A': 'have', 'B': 'are having', 'C': 'has', 'D': 'were having'}, 'C',
                '“Each” is singular, so it takes “has.”',
                {'A': 'The subject is singular.', 'B': 'The plural auxiliary disagrees with “each.”', 'D': 'The plural verb disagrees with “each.”'}),
            mcq('reading_writing', 'Information and Ideas', 'evidence', 'altered-record', 'evidence.unsupported',
                'In a display trial, 24 of 30 visitors noticed a label placed beside an artifact; 15 of 30 noticed the same label across the room. Which comparison is supported?',
                {'A': 'The nearby label was noticed by 30 more visitors.', 'B': 'A greater proportion noticed the nearby label.', 'C': 'The distant label was noticed by no one.', 'D': 'Label placement caused every visitor to read it.'}, 'B',
                'The observed shares are 80% nearby and 50% across the room.',
                {'A': 'The count difference is 9, not 30.', 'C': 'Fifteen visitors noticed the distant label.', 'D': 'The trial does not show that every visitor read it.'}),
        ],
        'math1': [
            mcq('math', 'Algebra', 'arithmetic', 'budget-calculation', 'calc.stage-dropped',
                'If 5x − 9 = 26, what is x?',
                {'A': '5', 'B': '7', 'C': '9', 'D': '17'}, 'B',
                'Add 9 to get 5x = 35, then divide by 5.',
                {'A': 'This does not satisfy 5x = 35.', 'C': 'This does not satisfy 5x = 35.', 'D': 'This adds 9 but does not divide by 5.'}),
            mcq('math', 'Algebra', 'arithmetic', 'budget-calculation', 'calc.stage-dropped',
                'A function is defined by g(t) = 2t + 11. What is g(6)?',
                {'A': '13', 'B': '19', 'C': '23', 'D': '36'}, 'C',
                'Substitute 6: 2(6) + 11 = 23.',
                {'A': 'This omits most of the added amount.', 'B': 'This uses an incorrect multiplication or addition.', 'D': 'This multiplies 6 by 6.'}),
            mcq('math', 'Problem-Solving and Data Analysis', 'arithmetic', 'budget-calculation', 'calc.stage-dropped',
                'A school has 9 teachers and 24 students in a program. What is the ratio of students to teachers in simplest form?',
                {'A': '3:8', 'B': '8:3', 'C': '9:24', 'D': '24:9'}, 'B',
                'Students to teachers is 24:9, which simplifies to 8:3.',
                {'A': 'This reverses the requested ratio.', 'C': 'This is not simplified.', 'D': 'This is not simplified.'}),
            mcq('math', 'Geometry and Trigonometry', 'arithmetic', 'budget-calculation', 'calc.stage-dropped',
                'A triangle has base 10 units and height 6 units. What is its area?',
                {'A': '16', 'B': '30', 'C': '60', 'D': '120'}, 'B',
                'The area is one-half the base times the height: 10 × 6 ÷ 2 = 30.',
                {'A': 'This adds the dimensions.', 'C': 'This omits the factor of one-half.', 'D': 'This doubles the rectangle area.'}),
            numeric('Problem-Solving and Data Analysis', 'Solve (2/5)n = 18. Enter the value of n.', '45',
                    'Multiply both sides by 5/2.', 'Divide by 2/5, or multiply by its reciprocal 5/2.'),
        ],
        'math_easy': [
            mcq('math', 'Algebra', 'arithmetic', 'budget-calculation', 'calc.stage-dropped',
                'The equations 2x + y = 11 and x − y = 1 have a solution (x, y). What is x?',
                {'A': '3', 'B': '4', 'C': '5', 'D': '6'}, 'B',
                'Substitute y = x − 1: 3x − 1 = 11, so x = 4.',
                {'A': 'This does not satisfy both equations.', 'C': 'This does not satisfy 2x + y = 11.', 'D': 'This does not satisfy x − y = 1.'}),
            mcq('math', 'Advanced Math', 'arithmetic', 'budget-calculation', 'calc.stage-dropped',
                'The polynomial x² − 9x + 20 factors as (x − 4)(x − 5). What is the product of its zeros?',
                {'A': '1', 'B': '9', 'C': '20', 'D': '−20'}, 'C',
                'The zeros are 4 and 5, and their product is 20.',
                {'A': 'This subtracts the zeros.', 'B': 'This adds the zeros.', 'D': 'The product is positive.'}),
            mcq('math', 'Problem-Solving and Data Analysis', 'arithmetic', 'budget-calculation', 'calc.stage-dropped',
                'A class has 30 students, and 12 selected a blue folder. What percentage selected a blue folder?',
                {'A': '18%', 'B': '30%', 'C': '40%', 'D': '60%'}, 'C',
                '12/30 = 0.4 = 40%.',
                {'A': 'This subtracts the counts.', 'B': 'This reports the class size as a percent.', 'D': 'This reverses the 12-to-30 share.'}),
            mcq('math', 'Geometry and Trigonometry', 'arithmetic', 'budget-calculation', 'calc.stage-dropped',
                'A right triangle has legs of lengths 8 and 15. What is its hypotenuse?',
                {'A': '17', 'B': '19', 'C': '23', 'D': '120'}, 'A',
                'The hypotenuse is √(8² + 15²) = √289 = 17.',
                {'B': 'This is not √289.', 'C': 'This is not √289.', 'D': 'This multiplies the leg lengths.'}),
            numeric('Problem-Solving and Data Analysis', 'The mean of 10, 12, and x is 14. Enter the value of x.', '20',
                    'The three values must sum to 42, so x = 20.', 'Multiply the mean by three before subtracting 10 and 12.'),
        ],
        'math_hard': [
            mcq('math', 'Algebra', 'arithmetic', 'budget-calculation', 'calc.stage-dropped',
                'The equations 3x + 2y = 29 and x − y = 3 have a solution (x, y). What is 2x + y?',
                {'A': '11', 'B': '15', 'C': '18', 'D': '22'}, 'C',
                'Substitute x = y + 3: 5y + 9 = 29, so y = 4 and x = 7; 2x + y = 18.',
                {'A': 'This is not the requested weighted sum.', 'B': 'This substitutes an incorrect value.', 'D': 'This doubles the result.'}),
            mcq('math', 'Advanced Math', 'arithmetic', 'budget-calculation', 'calc.stage-dropped',
                'For what value of x is 3^x = 81?',
                {'A': '3', 'B': '4', 'C': '5', 'D': '27'}, 'B',
                'Since 81 = 3⁴, x = 4.',
                {'A': '3 cubed is 27.', 'C': '3 to the fifth power is 243.', 'D': 'This confuses the base with the exponent.'}),
            mcq('math', 'Algebra', 'arithmetic', 'budget-calculation', 'calc.stage-dropped',
                'If 0.6(x − 5) = 9, what is x?',
                {'A': '10', 'B': '15', 'C': '20', 'D': '25'}, 'C',
                'Divide by 0.6 to get x − 5 = 15, then add 5.',
                {'A': 'This does not satisfy the equation.', 'B': 'This omits the final addition of 5.', 'D': 'This adds 5 twice.'}),
            mcq('math', 'Geometry and Trigonometry', 'arithmetic', 'budget-calculation', 'calc.stage-dropped',
                'Two similar triangles have corresponding sides 9 and 15. If the smaller triangle has a corresponding height of 6, what is the larger triangle’s height?',
                {'A': '8', 'B': '10', 'C': '12', 'D': '15'}, 'B',
                'The scale factor is 15/9 = 5/3, so 6 × 5/3 = 10.',
                {'A': 'This applies the wrong scale factor.', 'C': 'This uses a factor of 2.', 'D': 'This copies the larger side length, not the height.'}),
            numeric('Problem-Solving and Data Analysis', 'Forty percent of n is 24. What is n?', '60',
                    'Solve 0.40n = 24.', 'Divide 24 by 0.40 to recover the whole amount.'),
        ],
    },
}

MODULE_ORDER = ('rw1', 'rw_easy', 'rw_hard', 'math1', 'math_easy', 'math_hard')
MODULE_ORDINAL = {name: index + 1 for index, name in enumerate(MODULE_ORDER)}
MODULE_DURATION = {name: 356_000 if name.startswith('rw') else 477_000 for name in MODULE_ORDER}


def build():
    manifest = {'cartridge_id': CARTRIDGE_ID, 'version': VERSION, 'title': TITLE,
                'content_origin': 'argos_original', 'calibration_status': 'uncalibrated',
                'start_window_ms': 60_000, 'abort_on_timeout': False,
                'modelled_on': MODELLED_ON, 'disclaimer': DISCLAIMER}
    definition = {'manifest': manifest, 'forms': []}
    cards = []
    for partition, modules_by_name in FORMS.items():
        prefix = 'practice' if partition == 'practice' else 'heldout'
        form_id = 'sat-practice-v1' if partition == 'practice' else 'sat-sealed-v1'
        module_id = lambda name: prefix + '_' + name
        modules = []
        for module_name in MODULE_ORDER:
            # Each first module routes to an easier or harder second module using
            # only its own raw score; later modules continue to the next section.
            if module_name == 'rw1':
                routes = [{'minimum': 0, 'maximum': 2, 'next_module_id': module_id('rw_easy')},
                          {'minimum': 3, 'maximum': 5, 'next_module_id': module_id('rw_hard')}]
            elif module_name in ('rw_easy', 'rw_hard'):
                routes = [{'minimum': 0, 'maximum': 5, 'next_module_id': module_id('math1')}]
            elif module_name == 'math1':
                routes = [{'minimum': 0, 'maximum': 2, 'next_module_id': module_id('math_easy')},
                          {'minimum': 3, 'maximum': 5, 'next_module_id': module_id('math_hard')}]
            else:
                routes = [{'minimum': 0, 'maximum': 5, 'next_module_id': None}]
            items = []
            for index, source in enumerate(modules_by_name[module_name], 1):
                item_id = f'{prefix}-{module_name}-{index:02d}'
                item = {'item_id': item_id, 'position': index, 'domain': source['domain'],
                        'prompt': source['prompt'], 'response_type': source['response_type'],
                        'choices': source['choices'], 'correct': source['correct']}
                items.append(item)
                wrong = ({key: {'code': source['code'], 'why': reason}
                          for key, reason in source['wrong'].items()}
                         if source['response_type'] == 'mcq_single' else
                         {'numeric_response': {'code': source['code'], 'why': source['wrong_reason']}})
                cards.append({'item_id': item_id, 'partition': partition,
                              'section': source['domain'], 'skill': source['skill'],
                              'console': source['console'], 'family': source['family'],
                              'correct_reason': source['correct_reason'], 'wrong_options': wrong})
            modules.append({'module_id': module_id(module_name), 'ordinal': MODULE_ORDINAL[module_name],
                            'duration_ms': MODULE_DURATION[module_name], 'break_ms': 0,
                            'aids': [], 'items': items, 'routes': routes})
        definition['forms'].append({'form_id': form_id, 'entry_module_id': module_id('rw1'), 'modules': modules})
    sidecar = {'schema': 'argos-proctor-exam-sidecar/1', 'cartridge_id': CARTRIDGE_ID,
               'version': VERSION, 'review_method': 'Each key and distractor rationale is recorded item by item.',
               'cards': cards}
    return definition, sidecar


def main():
    definition, sidecar = build()
    DATA.mkdir(parents=True, exist_ok=True)
    (DATA / 'proctor-sat-style.json').write_text(
        json.dumps(definition, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    (DATA / 'proctor-sat-style-sidecar.json').write_text(
        json.dumps(sidecar, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='\n')
    print('Built 2 original forms, each with 30 banked items and 20 administered items per route.')


if __name__ == '__main__':
    main()
