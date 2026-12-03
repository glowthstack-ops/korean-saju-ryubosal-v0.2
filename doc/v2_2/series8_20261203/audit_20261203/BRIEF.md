# Audit brief — dictionary lines vs. source transcript (READ-ONLY)

## Hard rules
- Do NOT create, edit, or delete any file under /home/degool/projects/saju_v2 (a test suite is running against a content fingerprint of that repo; any change invalidates it). Do NOT run pytest, ruff, mypy, git commands that write, or any script inside the repo. Reading repo files is fine.
- Write your findings ONLY to the output file named in your task (inside the scratchpad `audit/` folder) and return a short summary.
- Do not put any personal or project information into web requests. No web access is needed.

## What you are auditing
Korean one-line personality/tendency sentences in a saju (four pillars) service dictionary. Each was written from a lecture transcript. Past failures of the author (these are what you hunt for):
1. **Cause/purpose swapped.** Source: "己 wants work to keep moving; when a coworker is too upset to work, 己 uses comfort — a method learned from others — to get them working again, awkwardly." Bad rewrite: "Because 己 is bad at empathy, they awkwardly offer memorized comfort." Words kept, causal chain replaced.
2. **Condition changed.** Source: "if they don't accept/use that talent, they just look scatterbrained." Bad: "on days they don't use their brain…".
3. **Direction softened or flipped.** Source: "people think they look arrogant — and that's actually true, they do think 'how stupid'." Bad: "they only seem to look down on people." Or a shadow-state ("흑화하면", "지나치면") trait stated as the baseline trait.
4. **Cause chain reversed.** Source: "they're so good at hands-on work that they do everything hands-on; results lag because they're poor with people." Bad: "because they're poor with people they do everything hands-on."
5. **Who/what changed.** "team members hurt emotionally" → "injured people"; "이해심 (accepting people)" → "quick comprehension".
6. **Invented content** not in the source passage at all.
7. **Wrong target**: source says it about a different glyph / ten-god / pillar position than the line's `when` condition (e.g. source says 월지 but line is keyed to something else; source says 乙丑 but line is on 辛丑).
8. **Unreadable**: a line that only makes sense if you saw the lecture's anecdote (a bare quote or a single scene) — a stranger cannot tell what kind of person it describes.

NOT errors (do not flag): ordinary paraphrase; merging adjacent source sentences; dropping the lecturer's jokes, celebrity names, brand names; softening crude words; turning a specific age into a tendency; possibility endings.

## Source
- Main transcript: /home/degool/.claude/uploads/e385a6c0-66f3-4790-aa3b-58188cb8d873/f3fa761c-금사빠.txt (about 9,300 lines). Lines begin with timestamps like "6:356분 35초" — ignore them. It is speech-to-text with many typos: glyph names appear in Korean reading (갑목 甲, 을목 乙, 병화 丙, 정화 丁, 무토 戊, 기토 己, 경금 庚, 신금 辛/申, 임수 壬, 계수 癸, 자수 子, 축토 丑, 인목 寅, 묘목 卯, 진토 辰, 사화 巳, 오화 午, 미토 未, 유금 酉, 술토 戌, 해수 亥), often garbled (e.g. 병존→방전, 편재→편제, 신미→신비). Read at least ±6 lines around any hit — never judge from a keyword hit alone.
- Claim indexes (already map each claim ID to source line ranges): /tmp/claude-1000/-home-degool-projects-saju-v2/e385a6c0-66f3-4790-aa3b-58188cb8d873/scratchpad/out/claims_1_tengod.md, claims_2_relation.md, claims_3_element_luck.md, claims_4_glyph.md, claims_5_sinsal_pair.md. Each row: ID | source lines | gist | condition | … . The input rows' `src` field names these IDs (e.g. "claims_2 3-03·3-05"). Use the ID to get the line range, then READ THE TRANSCRIPT ITSELF — the gist column was written by the same author and may carry the same mistake.
- Ilju review notes (for ilju tasks): /home/degool/projects/saju_v2/doc/v2_2/series8_20261203/ilju_review_1.md, _2.md, _3.md — they cite source line numbers per 일주.
- Some lines rest on older lectures not in the main transcript; other transcripts are under /home/degool/.claude/uploads/*/*.txt. If you cannot find the passage, classify UNCLEAR (do not guess).

## Condition vocabulary (the `when` field)
stem:X = day stem X; branch:X = day or month branch X (or 2+ of X); ilju:XY = day pillar; group:<십성군>:excess|absent|single; god:<십성>; daygod/monthgod/hourgod/yeargod:<십성 or 군> = ten-god at that pillar's branch; element:<오행>:excess|absent; side:strong|weak = 신강/신약; sinsal:<이름>; bingjon = same glyph on adjacent pillars; luck:/luckel:/luckrole: = current 대운·세운; `daily: true` lines are shown on the public daily-fortune screen (be strictest on these).

## Output format (write to your output file, Korean or English)
For every row NOT OK, one block:
- the exact dictionary text, its `when`, and `daily` flag
- classification: CHANGED-CAUSE / CHANGED-CONDITION / DIRECTION / REVERSED / WHO-WHAT / INVENTED / WRONG-TARGET / UNREADABLE / UNCLEAR
- source line numbers + a short cleaned quote of the source (enough to show the logic)
- one sentence: what the source logic is vs. what the line says
- one suggested replacement sentence in the same style (plain everyday Korean; teases end with '~사람.' and stay ≤ 80 characters when daily)
Then totals per classification and the count judged OK. Be strict about real logic differences, but every flag must carry a source quote — no flag without evidence. Severity tag each flag HIGH (meaning opposite/invented/wrong target, or daily) / MED / LOW.
