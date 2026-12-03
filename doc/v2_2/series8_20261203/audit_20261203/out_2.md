# Audit out_2 — in_2.json (232 rows, claims_2_relation) vs 금사빠 transcript

Row numbers = 0-based index in in_2.json. Transcript line numbers = f3fa761c-금사빠.txt.
Only NOT-OK rows get a block. Totals at the end.

## Daily rows (212·213·214) — checked first

Rows 212 (stem:甲), 213 (stem:庚), 214 (stem:戊), daily:true —
"하나 남은 걸 두고 눈치 보기 귀찮아서 그냥 남한테 줘 버리고 양보 잘한다는 말을 듣는 사람." (52자)
- Source 5465~5471: "일주나 월주가 갑경무에 들어가시거나 … 두 개 이상 … 하나 남아 있을 때 네가 먹네 내가 먹네 눈치 볼 바에는 귀찮아서 그냥 남 주는 사람들 … 남들의 기분 때문에 내가 그러는 사람들은 아니거든요 … 귀찮은 거예요 … 행동적으로는 비슷하게 보일 수 있어요."
- Cause (귀찮아서, not 남의 기분), behaviour (남 줘 버림) and the "looks like altruism" outcome (양보 잘한다는 말) are all kept. day stem ⊂ source condition (일주/월주 or 2+). Readable on its own. **OK — no flag** (all three).

## Batch 1 (rows 0–41, 104–114, 133–140, 203–214)

### Row 5 — MED — CHANGED-CAUSE
- text: "엄살인 줄 뻔히 알면서도 상대가 '나 좀 봐 줘' 하면 하던 걸 내려놓고 달려가는 사람." / when daygod:식상 / daily false
- source 8751~8754: "식상에 발달한 사람이 막 도망가잖아요 … 아야 하면서 절뚝 해 보세요. 바로 돌아옵니다 … 거짓말인 거 알면서도 돌아와요. 혹시 다쳤을까 이러면서. 이게 식상의 본성 … 약한 척, 상대가 필요한 척"
- Source: the trigger is a feigned injury/weakness and the motive is worry that the other is hurt (caretaking instinct). Line: the trigger becomes an attention request ("나 좀 봐 줘"), so the motive reads as giving in to attention-seeking, not worry for someone hurt/needy.
- suggest: "아픈 시늉인 줄 뻔히 알면서도 상대가 '아야' 하면 혹시 다쳤을까 싶어 하던 걸 내려놓고 달려가는 사람."

### Row 6 — HIGH — CHANGED-CAUSE (opposite of an explicit source statement)
- text: "겉모습 취향이 마음의 중심이라, 만나는 사람이 내 취향에서 멀어졌다 싶으면 다른 데로 눈이 가는 바람기가 드러날 수 있다. 여러 사람 힘들게 하지 않으려면 처음부터 내 취향에 맞는 사람을 고른다." / daygod:재성 / daily false
- source 8760~8765: "늙어서 못생겨졌네 버려. 이게 아니에요 … 같은 늙은 사람 중에서 비교합니다 … 살이 쪄도 살찐 사람끼리 비교 … 재성인 사람들이 바람을 피우는 건 처음에 얼굴을 안 봐서 그래요. 대운이나 세운에서 괜히 다른 기운을 받아 가지고 얼굴 말고 다른 거를 보고 만나면 괜히 나중에 바람을 피운다"
- Source: the cause is choosing someone who was never their type in the first place (picked on other grounds under a luck influence); a partner changing over time is explicitly *not* the cause. Line: "만나는 사람이 내 취향에서 멀어졌다 싶으면" makes drift-over-time the trigger — this also contradicts row 7 on the same condition ("세월이 흐르며 상대가 변하는 것은 흠으로 잘 보지 않는다").
- suggest: "겉모습 취향이 마음의 중심이라, 처음에 취향이 아닌 사람을 다른 조건을 보고 만나면 나중에 다른 데로 눈이 가는 바람기가 드러날 수 있다. 여러 사람 힘들게 하지 않으려면 처음부터 내 취향에 맞는 사람을 고른다."

### Row 13 — LOW — UNREADABLE (+ small INVENTED detail)
- text: "마음이 허할 때 먼저 연락하지는 않고 사람 많은 자리에 가서 가만히 앉아 있는 사람." / daygod:인성 / daily false
- source 8781~8782: "인성은 능동적이진 않아서 바람을 피우러 막 나가고 꼬시고 하진 않은데 … 사람 많은데 가서 가만히 앉아 있는 식으로 이렇게 은연 중에 어필을 하게 됩니다 … 비어버린 마음으로 사람 많은 거리에 나가 있는"
- Source: the point is passive self-display to be noticed (not seducing, but leaving room). Line drops "은근히 눈에 띄게 / 어필" so it reads as a merely lonely person sitting in a crowd; "먼저 연락하지는 않고" is not in the source (source: does not go out to seduce).
- suggest: "마음이 허해도 먼저 꾀러 나서지는 않고, 사람 많은 자리에 가만히 앉아 은근히 눈에 띄게 있는 사람."

### Row 23 — MED — WHO-WHAT
- text: "타고난 생김새보다 나를 위해 꾸미고 표현하는 데 신경을 쓰는 사람인지를 본다." / daygod:식상 / daily false
- source 548~550: "화려하고 꾸미고 표현을 잘하는 사람을 좋아해요 생긴 거는 좀 아니라도 자기 관리를 열심히 하고 옷도 좀 신경 쓰고 … 신경을 쓴다는게 중요한 거예요 … 이벤트도 좀 해주고 애정 표현도 많이 해주고"
- Source: the partner takes care of *themselves* (자기 관리, 옷차림) — effort on one's own appearance. Line: "나를 위해 꾸미고" makes the grooming something done *for me*.
- suggest: "타고난 생김새보다 자기를 가꾸고 옷차림에 신경을 쓰는 사람, 표현을 잘해 주는 사람인지를 본다."

### Rows 210·211 — LOW — CHANGED-CONDITION
- 210 text: "이겨 내고 고치려 하기보다 나를 편하게 해 주는 환경으로 먼저 옮겨 간다." / sinsal:귀문관살 / advice / daily false
- 211 text: "감정을 크게 오르내리며 드러내는 사람과는 거리를 둔다. 딱 끊기 어려우면 답을 짧게 하고 흘려 넘긴다." / sinsal:귀문관살 / advice / daily false
- source 5501~5505: "귀문사를 가지고 있는데 부개(두 개) 이상 발현해서 되게 강하다던가 아니면 되게 신약하다던가 그런 분들은 … 환경으로 옮겨 가시는게 … 내가 타인의 감정이 너무 공감을 해서 힘들다 그러면은 … 극단적으로 감정을 표현하는 사람을 멀리 하세요"
- Source addresses only strongly-expressed 귀문관살 (two or more) or very weak charts; line fires on any single 귀문관살. Logic is otherwise intact (advice, not a trait), hence LOW.
- suggest (210): "귀문관살이 겹쳐 예민함이 크게 느껴진다면, 이겨 내고 고치려 하기보다 나를 편하게 해 주는 환경으로 먼저 옮겨 간다." (or gate on 2+ 귀문관살 if the grammar allows)

### Checked OK in batch 1 (no flag)
0, 1, 2, 3, 4, 7, 8, 9, 10, 11, 12, 14, 15, 16, 17, 18, 19, 20, 21, 22, 24, 25, 26, 27, 28, 29–33, 34–38, 39, 40, 41, 104–114, 133–135, 137, 139, 140, 203–209, 212–214.
Notes on borderline OKs:
- 25 (식상 '내색하지 않는 편이라면'): source 552~553 "그런 스타일이 아니라면 … 조용히 애정 포인트 차감 … 제로에 수렴하는 순간에 헤어지자" — "그런 스타일" most naturally = the 식상 person who otherwise makes a fuss (난리); author's reading holds.
- 29–38 (연지·시지 × 일지 유형 descriptions): mapping supported by 583~590 and the worked example 596~598 (연지 비견 = 소꿉친구, 일지 정인 = 애 잘 키워줄 사람).
- 14·18 use group:재성/관성:excess for the source's 재성혼잡/관살혼잡 (3498~3501); the lecturer herself equates 관 many with 관살혼잡 (3391~3392), so not flagged.
- 111 ("겉으로는 감쪽같이 티를 안 내는"): supported by 22~25 ("관은 … 티가 안 나 … 음소거 남미"), although 3406 says "좀 잘 숨겨 보세요".

## Batch 2 (rows 42–103, 115–132, 141–202, 215–231)

### Row 6 — severity raised to HIGH (see block above) — opposite of an explicit source statement
- Source 8760~8762 says outright "늙어서 못생겨졌네 버려. 이게 아니에요" — change over time is explicitly *not* the trigger; the line makes "취향에서 멀어졌다 싶으면" the trigger and contradicts row 7 on the same key (daygod:재성). Keep the replacement given above.

### Row 231 — HIGH — WRONG-TARGET
- text: "자식 앞에서만큼은 본보기가 되려고, 혼자서는 대충 넘기던 규칙까지 꼬박꼬박 지키는 사람." / hourgod:정관 / edit / daily false
- source 6306: "관성은 얘 사람 만들어야 돼. 나도 얘한테 규범이 돼야 돼. 모범이 되는 부모가 돼야 되고" (= hourgod 관성, any chart). 6312~6316: "내 사주 전반에 관성이 한 개도 없어요 … 시주에서 유일하게 관을 보잖아요 … 신호등도 대충 보고 … 건너고 이런 사람이었는데 … 꼭 초록불에 건너야겠어" (= onlyhour:관성 only).
- Source: "used to brush rules off" belongs only to a chart with no 관성 outside the hour pillar; for hourgod 관성 in general the source says only "I must be the model and keep norms for the child". The line attaches the onlyhour trait to every hourgod:정관 chart — a person full of 관성 elsewhere would be told they used to ignore rules.
- suggest: "자식 앞에서만큼은 본보기가 되어야 한다며 규칙과 도리를 더 꼬박꼬박 지키려는 사람." (keep the '대충 넘기던' version only on onlyhour:관성, where row 99 already covers it)

### Row 46 — MED — DIRECTION (overstated)
- text: "나이를 따진 적이 없는데 만나고 보면 늘 연하인 사람." / daygod:편재 / tease / daily false
- source 8632~8637: "한 글자라도 편재 깔면 살다가 한 번은 연하 만나게 돼 있어요 … 딱히 연상이나 연하를 가리지는 않아요 … 나는 10대에도 20대가 좋았고 20대에도 20대가 좋았는데 내가 30대가 되니까 20대가 연하가 돼서 … 살다 보면 분명히 연하를 만나는 날이 온다"
- Source: they don't select by age; younger partners appear as they themselves age ("한 번은 … 만나는 날이 온다"). Line: "늘 연하" turns this into "always younger", which the source contradicts (when young they liked people older than themselves).
- suggest: "나이를 따진 적이 없는데 나이가 들수록 만나는 사람이 어느새 연하가 되어 있는 사람."

### Rows 118·122 — MED — CHANGED-CONDITION
- text: "잘 다듬어지고 책임감에 의리까지 갖췄는데, 재미가 들어갈 틈이 없다는 말을 듣는 사람." / 118 daygod:정관, 122 monthgod:정관 / tease / daily false
- source 3742~3746: "잘 다듬어져 있는 사람들 … 그리고 여기에 식상도 … 있잖아요 그러면은 책임감도 있습니다 … 거기에 또 경금이 또 하나 들고 있어 … 의리도 있어 … 도덕성도 있어 … 문제가 뭡니까 노잼이에요 … 여기에 재미가 들어갈 틈이 없어요"
- Source: 책임감 comes only when 식상 is added, 의리 only when a 庚 is added, and "no room for fun" is said of that stacked combination. Line gives the full stack (책임감·의리) to every 정관 day/month branch.
- suggest: "반듯하게 잘 다듬어져서 사회생활은 무난한데, 재미가 들어갈 틈이 없다는 말을 듣는 사람."

### Row 171 — MED — CHANGED-CONDITION
- text: "나를 잘 다듬어 밖에 보이려는 기질이 강해서, 가까운 사람에게 속마음이나 다듬지 않은 모습을 보이는 것을 몹시 두려워한다." / group:재성:excess+group:관성:excess / scene / daily false
- source 6586~6588: "재관이 많다 보니까 나를 잘 꾸며서 외부에 보여 주려는 기질도 강해요. 내 속마음 … 정제되지 않은 모습을 보여 주는 거를 되게 두려워해요. 그래서 인성하고 비겁이 균형 있게 발달을 해 있으면 … 친한 사람한테는 본 모습을 보여주고 균형을 맞추는데 인성이 부족하면요 흐름이 막혀요."
- Source: with 인성·비겁 in balance, the 재관 person *does* show the true self to close people; the fear of showing it to close people is the 인성-absent case. Line, without 인성:absent in `when`, says they fear showing it *to close people* — the opposite of what the source says for charts that have 인성.
- suggest: add group:인성:absent to `when` (as rows 172~174 have), or reword: "나를 잘 다듬어 밖에 보이려는 기질이 강해서, 속마음이나 다듬지 않은 모습을 보이는 데 겁이 나기 쉽다."

### Row 201 — MED — CHANGED-CONDITION (row 202 same, LOW)
- 201 text: "남에 대한 욕구가 많은 편이다 — 꼭 사람을 찾아다닌다는 뜻은 아니다. 내 안에서 여러 기운이 섞이고 부딪히는 데 익숙해서, 남과 불꽃 튀는 사이도 하나로 어우러지는 사이도 잘 만든다." / hapmany / scene
- 202 text: "가까운 자리에서 생각도 많고 행동도 많을 수 있는데, 남에게 해를 끼치는 것이 아니라 건강하고 활발한 것이다." / hapmany / scene
- source 3534~3545: "합하고 충이 많은 경우 … 합충이 두 세 개씩 있다 하시면 많은 거예요 … 융합되고 부딪혀서 새로운 에너지가 발생하는 거에 익숙하다 … 충으로는 부딪쳐서 이렇게 불꽃을 내는 거거든요 그리고 합은 이렇게 합쳐"
- Source condition is 합 *and* 충 (the "부딪힘·불꽃" half comes from 충). Line keyed hapmany only, so a chart with many 합 and no 충 is told it is used to clashing and makes sparks. Rows 175~178 on the same lecture family correctly use hapmany+anyclash.
- suggest: change `when` to hapmany+anyclash for both rows (text can stay).

### Row 43 — LOW — DIRECTION
- text: "아랫사람에게는 멋진 선배, 든든한 연장자의 모습을 보여 주는 식으로 다가간다." / god:상관 / scene
- source 8614~8621: "내가 연하를 꼬신 거냐, 연하가 나에게 꼬인 거냐는 차이가 크잖아요 … 연하가 꼬이는 사주 … 상관은 멋진 선배의 모습, 멋진 연장자의 모습을 보여주니까 연하에게 인기가 많을 수밖에 없습니다"
- Source places 상관 under "younger people are drawn to them" and explicitly separates that from "they approach the younger"; line says they approach ("다가간다"). Condition is also only god:상관 while the source's frame is 식상 발달(30%+).
- suggest: "아랫사람에게 멋진 선배, 든든한 연장자의 모습을 보여 줘서 어린 사람들이 잘 따른다."

### Row 59 — LOW — CHANGED-CONDITION
- text: "예민해서 남과 같이 살면 거슬리고 화날 일이 많다." / sinsal:현침 / scene
- source 4428~4429: "현침살이 있거나 사주에 두 개 이상 뭐 세 개 이렇게 있으신 분들이나 금이 되게 발달하신 분들 … 30% 이상 … 예민해서 남하고 살면 화날 일이 많습니다"
- Source counts 현침 two or three or more; line fires on any 현침. Logic otherwise kept.
- suggest: keep text; gate on 2+ 현침 if the grammar allows, else "현침이 여럿이면 예민해서 남과 같이 살 때 거슬리고 화날 일이 많다."

### Rows 82·90 — LOW — CHANGED-CONDITION
- 82 text: "결혼하거나 독립한 뒤에도 본가를 책임지려 해서, 자식인데 부모처럼 구는 일이 많다." / monthgod:식상
- 90 text: "다 큰 자식도 철이 덜 든 예술가처럼 보여서 계속 뒷바라지해 줘야 할 것 같은 사람." / hourgod:식상 / tease
- source 6274~6276: "위아래 다 식상으로 까신 분들 … 독립을 되게 늦게 하거나 … 심지어 결혼을 하거나 독립을 해도 … 내가 자식인데 오히려 부모 같이 행동하는 경우가 많습니다" / 6332~6335: "부모가 자식궁에 시주의 식상만 두 개 들고 있어요 … 물가에 내놓은 아기 … 아티스트인가 봐 … 피와 살을 갈아서 계속 키워야"
- Both statements are made for the pillar with 식상 on *both* stem and branch; lines fire on the branch alone. Content is otherwise accurate.
- suggest: gate on stem+branch both 식상 if available; otherwise soften: "월주가 위아래 모두 식상이면 결혼하거나 독립한 뒤에도 본가를 책임지려 …"

### Rows 93–97 — LOW — WHO-WHAT
- text (all five): "내 삶에 없던 모습을 자식에게서 처음 겪게 되기 쉽다. 낯설어서 당황스러울 뿐 사이가 나쁜 것이 아니고, 오히려 없던 편안함과 즐거움이 될 수 있다." / onlyhour:비겁·식상·재성·관성·인성 / advice
- source 6325~6329: "내가 나머지 사주에 없는게 시주에 오면은 내가 이런 걸 낳았다 이런 생각을 해요 … 얘가 진짜 그런 앤지 아닌지는 모르는 거예요 … 그대가 생각하는 내 자식에 대한 입장인 거고 … 다 내 인식의 문제입니다"
- Source stresses this is the parent's *perception* of the child (the child may not be like that); line states the trait as something the child actually shows ("자식에게서 … 모습").
- suggest: "내 삶에 없던 모습을 자식에게서 보게 된다고 느끼기 쉽다 — 아이가 정말 그런지는 따로 봐야 한다. 낯설어서 당황스러울 뿐 사이가 나쁜 것이 아니고, 오히려 없던 편안함과 즐거움이 될 수 있다."

### Row 115 — LOW — CHANGED-CONDITION
- text: "고루 갖췄어도 힘이 약한 편이면 견디는 힘이 약해서, 밖에서 오는 일에 상처를 받기 쉽다." / even+side:weak
- source 3711~3713: "일지에서 인성 혹은 식신을 깔고 있지 않거나 너무 신약한 경우에 오행 구족이 좀 내구도가 약한 편 … 상처를 잘 받아요"
- Source: "너무 신약" (very weak), or 일지 not 인성/식신. Line: any weak. Mild broadening.
- suggest: "고루 갖췄어도 힘이 많이 약한 편이면 견디는 힘이 약해서, 밖에서 오는 일에 상처를 받기 쉽다."

### Row 149 — LOW — WHO-WHAT
- text: "좋아하는 대상이 공격받으면 본인 일보다 먼저 나서서 맞선다 — 내 편일 때 가장 든든한 사람이다." / group:식상:excess
- source 1644~1646: "쿨러가 오거나 그러면은 저보다 먼저 이제 득달같이 가가지고 뭐라고 해주시고 … 내 편일 때 그렇게 든든할 수가 없습니다"
- Source: they confront attackers before the attacked person (the lecturer) can react. Line: "본인 일보다 먼저" = they put it ahead of their own affairs — a different comparison.
- suggest: "좋아하는 대상이 공격받으면 당사자보다 먼저 나서서 맞선다 — 내 편일 때 가장 든든한 사람이다."

### Row 152 — LOW — UNREADABLE
- text: "보기 좋은 것을 아끼는 마음은 누구에게나 있는 것이라 나쁜 것이 아니다." / god:편재 / scene
- source 1657~1660: "편재 … 잘생기고 예쁜 거 정말 좋아하거든요 … 이게 나쁜 건 아니잖아요 … 보물을 아끼는 마음은 원래 만고 공통"
- The line is only the lecturer's reassurance; on its own a reader cannot tell what trait it describes (liking good-looking people).
- suggest: "잘생기고 예쁜 사람을 유난히 좋아하는데, 보기 좋은 것을 아끼는 마음은 누구에게나 있는 것이라 나쁜 것이 아니다."

### Rows 215·216 — LOW — CHANGED-CONDITION
- 215: "문제의 까닭을 명식에서 찾기보다 내 행동과 상황에서 찾는 편이 훨씬 도움이 된다." / even / advice
- 216: "안 하고도 살아진다면 안 해도 된다. 편하게 타고났으면 편하게 살면 된다." / even / advice
- source 2458~2461, 2468~2472: "오행이 비슷하게 분포하면서 비견 식신 정재 정관 정인 이런 것들로만 아름답게 이루어진 분들 … 사주상의 문제가 없으니까 문제를 사주에서 찾지 마시고 … 편하게 태어나셨으면 편하게 사시면 됩니다"
- Source premise is even *and* all 정-side glyphs ("no problem in the chart"); line fires on even alone (could be full of 편 glyphs).
- suggest: `when` even+lean:정 (claim 17-01 already names it).

### Rows 217·218·222·223 — LOW — CHANGED-CONDITION (intensity)
- 217 "조언을 들을 땐 '꼭 그럴게요' 해 놓고 …" (side:strong tease); 218 "조언을 들을 때는 적거나 녹음해서 …" (side:strong advice); 222 "조언을 들을 땐 '그럴 수도 있겠네요' …" (side:weak tease); 223 "처음부터 삶의 큰 문제를 들고 가지 않는다 …" (side:weak advice)
- source 2475~2477 "너무 신강하면 … 오른쪽에 이렇게 치우쳐 계신 분들"; 2490 "너무 신약한 사주 가지고 계신 분들 … 왼쪽에 치우쳐 계신 분들"
- Source applies these to the extremes; lines fire on any 신강/신약. (Rows 219·220·224·225·226 rest on the general 신강/신약 passages 2505~2523 and are fine.) Accepted if the grammar has no intensity; noted for completeness.

### Row 227 — LOW — WHO-WHAT
- text: "힘 있는 사람 곁에 붙어 같은 사람이 되기 쉬우니, 그런 자리라면 빨리 빠져나온다." / polarity:음+side:weak / advice
- source 2512~2514: "갑질이 난무하는 회사에서 버틴다 이런 거 하지 마세요 … 내가 음간의 신약하다 이러면은 그냥 본인이 빌런이 바로 돼 버릴 거예요. 나쁜 사장님 있는데 바로 그 옆에 붙어 가지고 … 빨리 빠져나오세요"
- Source: it is the *abusive* boss in a 갑질 workplace they attach to and become like; line says just "힘 있는 사람", and "그런 자리" has no referent in a stand-alone line.
- suggest: "갑질하는 윗사람 곁에 붙어 그 사람을 닮아 가기 쉬우니, 그런 일터라면 빨리 빠져나온다."

### Checked OK in batch 2 (no flag)
42, 44, 45, 47–58, 60–81, 83–89, 91, 92, 98–103, 116, 117, 119–121, 123–132, 136, 138, 141–148, 150, 151, 153–170, 172–200, 219–221, 224–226, 228–230.
Notes on borderline OKs:
- 58 (金 excess "작은 것까지 다 눈에 들어와서"): source 4429 only says "예민해서"; the added cause matches 5425~5426 (金's sensitivity = to incoming stimuli), so not flagged.
- 103 (onlyhour:인성) generalises a single counselling case (6336~6339) but the lecturer generalises it herself (6339~6341).
- 159/160 ("굳이 챙길 사이가 아니다 싶으면"): source 5987~5989 example is a friend ("내가 굳이 내 친구한테 뭐 해 줘야 돼?") = not someone I need to be careful with; the wording carries that.
- 182/188 (재관 '흑화', 겁재 냉정): shadow states are kept conditional ("급할 때", "괴로움을 잘 다루지 못하거나 … 들어가면"), matching 7928, 7988~7990.

## Totals

| classification | rows | count |
|---|---|---|
| CHANGED-CAUSE | 5, 6 | 2 |
| CHANGED-CONDITION | 59, 82, 90, 115, 118, 122, 171, 201, 202, 210, 211, 215, 216, 217, 218, 222, 223 | 17 |
| DIRECTION | 43, 46 | 2 |
| REVERSED | — | 0 |
| WHO-WHAT | 23, 93, 94, 95, 96, 97, 149, 227 | 8 |
| INVENTED | — (row 13 has a small invented detail, counted under UNREADABLE) | 0 |
| WRONG-TARGET | 231 | 1 |
| UNREADABLE | 13, 152 | 2 |
| UNCLEAR | — | 0 |
| **flagged rows** | | **32** |
| **OK** | | **200** |

Severity: HIGH 2 (rows 6, 231) · MED 7 (5, 23, 46, 118, 122, 171, 201) · LOW 23.
Daily rows (212·213·214): all OK.
