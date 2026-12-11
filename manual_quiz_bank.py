"""Curated, context-based 40-question banks for the six demo lessons.

These questions are written locally and do not call Gemini. Run
`python populate_quiz_bank.py --replace` to backfill the current database.
"""

import json


def _rows(items):
    result = []
    for index, (prompt, correct, distractors, explanation) in enumerate(items):
        options = list(distractors[:])
        options.insert((index * 3) % 4, correct)
        result.append({"prompt": prompt, "options": options,
                       "correct_index": options.index(correct), "explanation": explanation})
    assert len(result) == 40 and all(len(x["options"]) == 4 for x in result)
    return result


def present_perfect():
    data = [
        ("Maya has just checked the shared folder. She ____ the final report there, so the team can read it now.", "has uploaded", ["uploaded", "have uploaded", "has upload"], "現在完成式連結剛完成的動作與目前結果；Maya 是第三人稱單數，用 has + 過去分詞。"),
        ("The classroom is empty now. The students ____ home already.", "have gone", ["went", "has gone", "have went"], "already 表示動作已完成且與現在相關；students 是複數，用 have gone。"),
        ("I can't find my access card. I ____ it somewhere in the library.", "have left", ["left", "has left", "have leave"], "遺失造成現在找不到的結果，適合用 have + 過去分詞。"),
        ("Nina moved to Kaohsiung in 2021 and still lives there. She ____ there since 2021.", "has lived", ["lived", "have lived", "has live"], "since + 起點搭配持續到現在的現在完成式；Nina 用 has。"),
        ("Our club started in March and is still active. We ____ together for eight months.", "have worked", ["worked", "has worked", "have work"], "for + 一段期間，且狀態延續到現在，用 have + 過去分詞。"),
        ("The tickets are sold out, but Leo ____ them yet.", "hasn't bought", ["didn't buy", "haven't bought", "hasn't buy"], "yet 常用於現在完成式否定句，表示截至目前尚未完成；Leo 用 hasn't。"),
        ("The kitchen smells wonderful because Dad ____ a fresh loaf of bread.", "has baked", ["baked", "have baked", "has bake"], "剛完成的烘焙造成現在聞得到香味，用 has baked。"),
        ("We ____ that documentary twice, so let's choose a different one tonight.", "have seen", ["saw", "has seen", "have saw"], "twice 表示截至目前的經驗次數，主詞 we 用 have seen。"),
        ("The project is ready for review. The design team ____ every page.", "has checked", ["checked", "have checked", "has check"], "現在可供檢查是已完成工作的結果；team 作單數集合名詞，用 has。"),
        ("I ____ three applications so far this week, and I plan to send one more.", "have submitted", ["submitted", "has submitted", "have submit"], "so far this week 表示尚未結束的期間，用現在完成式。"),
        ("Ava is nervous about flying, but she ____ abroad before.", "has never flown", ["never flew", "have never flown", "has never flew"], "before 表示人生經驗；Ava 用 has，fly 的過去分詞是 flown。"),
        ("The printer is working again. We ____ the paper jam.", "have fixed", ["fixed", "has fixed", "have fix"], "修好後目前可使用，強調現在結果，用 have fixed。"),
        ("My brother ____ his glasses, so he can read the sign clearly now.", "has found", ["found", "have found", "has find"], "find 的過去分詞是 found；目前看得清楚是動作結果。"),
        ("The guests aren't here yet. Their train ____ at the station.", "hasn't arrived", ["didn't arrive", "haven't arrived", "hasn't arrive"], "yet 表示截至現在仍未到；train 是單數，用 hasn't arrived。"),
        ("Our neighbors ____ the same house for more than twenty years and still enjoy it.", "have owned", ["owned", "has owned", "have own"], "own 是持續狀態，for more than twenty years 連到現在，用 have owned。"),
        ("The baby is quiet because she ____ asleep.", "has fallen", ["fell", "have fallen", "has fell"], "fall 的過去分詞是 fallen；現在安靜是剛入睡的結果。"),
        ("I know this song well. I ____ it many times.", "have heard", ["heard", "has heard", "have hear"], "many times 表示到現在累積的經驗次數。"),
        ("The museum is closed today. It ____ its opening hours for the winter.", "has changed", ["changed", "have changed", "has change"], "目前的營業時間已改變，change 用過去分詞 changed。"),
        ("We ____ the new science teacher, so we don't know what class will be like yet.", "haven't met", ["didn't meet", "hasn't met", "haven't meet"], "截至現在尚無見面經驗，用 haven't met。"),
        ("The weather is much warmer. The cold front ____ the area.", "has left", ["left", "have left", "has leave"], "冷氣團離開造成現在變暖；front 是單數，用 has left。"),
        ("Ella ____ her password, so she can sign in again now.", "has reset", ["reset", "have reset", "has resetting"], "目前能登入是重設密碼的結果；Ella 用 has reset。"),
        ("I ____ this recipe before, so I know it needs less sugar.", "have tried", ["tried", "has tried", "have try"], "before 表示過去到現在的經驗，主詞 I 用 have tried。"),
        ("The twins ____ their homework, and now they can go outside.", "have finished", ["finished", "has finished", "have finish"], "作業完成使他們現在能出門；twins 是複數，用 have。"),
        ("The manager ____ the proposal yet, so we are still waiting for approval.", "hasn't read", ["didn't read", "haven't read", "hasn't reads"], "yet 用現在完成式表示截至目前仍未完成；manager 是單數。"),
        ("This is the most useful app I ____ this year.", "have downloaded", ["downloaded", "has downloaded", "have download"], "this year 尚未結束，描述目前為止的經驗用現在完成式。"),
        ("Since the repair, the elevator ____ without any problems.", "has worked", ["worked", "have worked", "has work"], "since 引出從過去延續到現在的情況；elevator 用 has。"),
        ("The children are excited because they ____ their first snowman.", "have built", ["built", "has built", "have build"], "目前很興奮是完成堆雪人的結果；build 的過去分詞是 built。"),
        ("I ____ my old classmates since graduation, but we are meeting this weekend.", "haven't seen", ["didn't see", "hasn't seen", "haven't saw"], "since graduation 表示到現在都沒有見面，用 haven't seen。"),
        ("The chef ____ the soup, and it tastes much better now.", "has seasoned", ["seasoned", "have seasoned", "has season"], "現在味道變好是調味後的結果；chef 用 has。"),
        ("Our team ____ four matches so far, and the season is not over.", "has won", ["won", "have won", "has winned"], "so far 且賽季尚未結束，描述目前累積成果；team 作單數。"),
        ("The road is wet because it ____ all morning.", "has rained", ["rained", "have rained", "has rain"], "早上下雨造成現在路面濕，使用現在完成式。"),
        ("You look different! ____ you ____ your hair?", "Have / cut", ["Did / cut", "Has / cut", "Have / cutted"], "外貌變化與現在相關，用 Have you cut...?；cut 的過去分詞仍是 cut。"),
        ("The library ____ a quiet study room, so students can use it now.", "has opened", ["opened", "have opened", "has open"], "新開放的空間目前可使用；library 是單數，用 has opened。"),
        ("We ____ the instructions carefully, but one step is still unclear.", "have read", ["read yesterday", "has read", "have reading"], "主詞 we 搭配 have + 過去分詞 read；句子著重目前理解狀況。"),
        ("Mia ____ her lunch already, so she isn't hungry.", "has eaten", ["ate", "have eaten", "has ate"], "already 表示午餐已吃完且影響現在；eat 的過去分詞是 eaten。"),
        ("The company ____ its website twice this month, and the month is still going.", "has updated", ["updated", "have updated", "has update"], "this month 尚未結束，累積次數用現在完成式；company 作單數。"),
        ("I ____ my umbrella, and now I'm getting wet in the rain.", "have forgotten", ["forgot", "has forgotten", "have forgot"], "忘記帶傘造成現在淋雨；forget 的過去分詞是 forgotten。"),
        ("The patient ____ much better since the new treatment began.", "has felt", ["felt", "have felt", "has feel"], "since 表示從治療開始延續到現在；patient 是單數，用 has felt。"),
        ("They ____ the same coach for three seasons, and they trust her advice.", "have had", ["had", "has had", "have have"], "for three seasons 且仍信任教練，描述持續到現在的經驗；have 的過去分詞是 had。"),
        ("The emails ____ just ____; please check your inbox.", "have / arrived", ["did / arrive", "has / arrived", "have / arrive"], "just 表示剛發生；emails 是複數，使用 have + arrived。"),
    ]
    return _rows(data)


def time_prepositions():
    data = [
        ("The new semester begins ___ September.", "in"), ("Our flight lands ___ 6:45 a.m.", "at"),
        ("The workshop is ___ Friday afternoon.", "on"), ("The city gets very humid ___ summer.", "in"),
        ("Please submit the form ___ May 18.", "on"), ("The doors open ___ noon.", "at"),
        ("My grandparents moved here ___ 1998.", "in"), ("We usually have a staff meeting ___ Mondays.", "on"),
        ("The fireworks start ___ midnight.", "at"), ("She likes to read ___ the evening.", "in"),
        ("The exam is scheduled ___ Tuesday morning.", "on"), ("The museum closes ___ 5:30 p.m.", "at"),
        ("Many flowers bloom ___ spring.", "in"), ("The restaurant is busiest ___ weekends.", "on"),
        ("Our anniversary falls ___ August 12.", "on"), ("The lecture starts ___ the beginning of the hour, at 10:00.", "at"),
        ("He was born ___ the twentieth century.", "in"), ("The final will take place ___ the first day of June.", "on"),
        ("I prefer not to drive ___ rush hour.", "at"), ("The library is quiet ___ the afternoon.", "in"),
        ("We are meeting ___ Christmas Day.", "on"), ("The train leaves ___ 11:08 exactly.", "at"),
        ("The leaves turn red ___ autumn.", "in"), ("The application deadline is ___ October 31.", "on"),
        ("The baby often wakes up ___ night.", "at"), ("They got married ___ 2015.", "in"),
        ("The school concert is ___ Thursday evening.", "on"), ("The online sale ends ___ sunrise tomorrow.", "at"),
        ("Our office has a short break ___ lunchtime.", "at"), ("The town holds a lantern festival ___ winter.", "in"),
        ("The appointment is ___ the 14th of April.", "on"), ("The bus arrives ___ exactly 8 o'clock.", "at"),
        ("She started learning English ___ childhood.", "in"), ("The match is ___ Sunday, not Saturday.", "on"),
        ("The café serves breakfast ___ 7:00 to 10:30.", "from"), ("The office is closed ___ public holidays.", "on"),
        ("We saw the northern lights ___ a clear December night.", "on"), ("The team will announce the result ___ the end of the day.", "at"),
        ("Many people travel ___ the Lunar New Year holiday.", "during"), ("The temperature is lowest ___ dawn.", "at"),
    ]
    notes = {"in": "月份、年份、季節或較長時間區段通常用 in。", "on": "日期、星期與特定某一天通常用 on。", "at": "精確時間與特定時間點通常用 at。", "from": "from 用來標示起始點，常與 to 搭配。", "during": "during 表示在某一段期間之中。"}
    return _rows([(f"情境填空：{s.replace('___', '____')}", ans, [x for x in ("in", "on", "at", "during") if x != ans][:3], notes[ans]) for s, ans in data])


def conditionals():
    data = [
        ("If you heat ice, it ____.", "melts", ["will melt", "would melt", "melted"], "零條件句描述普遍事實，if 子句與結果子句都用現在式。"),
        ("If plants don't get enough light, they ____ well.", "don't grow", ["won't grow", "wouldn't grow", "didn't grow"], "描述一般規律時用零條件句：if + 現在式，現在式。"),
        ("If water reaches 100°C, it ____.", "boils", ["will boil", "would boil", "boiled"], "自然定律使用零條件句，兩個子句都用現在式。"),
        ("If you mix blue and yellow, you ____ green.", "get", ["will get", "would get", "got"], "一般事實的結果用現在式 get。"),
        ("If people don't sleep enough, they often ____ tired.", "feel", ["will feel", "would feel", "felt"], "習慣性、普遍結果使用零條件句。"),
        ("If metal gets hot, it ____.", "expands", ["will expand", "would expand", "expanded"], "科學規律用 if + 現在式，結果也用現在式。"),
        ("If you press this button, the machine ____ automatically.", "starts", ["will start", "would start", "started"], "這是機器的一般操作規律，所以用零條件句。"),
        ("If the sun sets, the sky gradually ____ darker.", "gets", ["will get", "would get", "got"], "固定自然現象以現在式描述。"),
        ("The forecast says it may rain. If it does, we ____ the picnic indoors.", "will move", ["move", "would move", "moved"], "真實可能的未來使用第一條件句：if + 現在式，will + 原形。"),
        ("If the train is late, I ____ you from the station.", "will call", ["call", "would call", "called"], "未來可能發生的條件搭配 will + 原形。"),
        ("If you finish the report tonight, the manager ____ it tomorrow.", "will review", ["reviews", "would review", "reviewed"], "條件在未來可能實現，結果用 will review。"),
        ("We ____ the match if we leave now; the stadium is only ten minutes away.", "will catch", ["catch", "would catch", "caught"], "if 條件可能成立，結果使用第一條件句。"),
        ("If Emma studies the map, she ____ the museum easily.", "will find", ["finds", "would find", "found"], "第一條件句用現在式表示條件、will + 原形表示未來結果。"),
        ("If the shop still has the jacket, I ____ it after work.", "will buy", ["buy", "would buy", "bought"], "未來有可能買到，使用 will buy。"),
        ("If you send me the address, I ____ a taxi to your hotel.", "will book", ["book", "would book", "booked"], "真實未來條件的結果子句用 will + 動詞原形。"),
        ("If the meeting ends early, our team ____ dinner together.", "will have", ["has", "would have", "had"], "可能發生的未來結果用 will have。"),
        ("I don't have a car. If I ____ one, I would drive to work.", "had", ["have", "will have", "had had"], "第二條件句描述與現在事實相反或不太可能的假設，if 子句用過去式。"),
        ("If Daniel lived closer, he ____ us more often.", "would visit", ["will visit", "visits", "would have visited"], "第二條件句結果用 would + 原形，表示現在的假設結果。"),
        ("If I were the team leader, I ____ the schedule differently.", "would organize", ["will organize", "organized", "would have organized"], "與現在事實相反的假設用 would + 原形。"),
        ("If the apartment weren't so small, we ____ a piano.", "would buy", ["will buy", "bought", "would have bought"], "第二條件句的結果是現在或未來的假設，用 would buy。"),
        ("If Mia knew his number, she ____ him right now.", "would call", ["will call", "calls", "would have called"], "knew 表示現在不知情的假設，結果用 would + 原形。"),
        ("If our office had more windows, it ____ brighter.", "would be", ["will be", "is", "would have been"], "第二條件句的結果描述現在假設狀態：would be。"),
        ("If I spoke Japanese fluently, I ____ for that position.", "would apply", ["will apply", "apply", "would have applied"], "與現在能力相反的假設，結果用 would apply。"),
        ("If the hotel were cheaper, we ____ there for a week.", "would stay", ["will stay", "stayed", "would have stayed"], "were 表示假設情境，結果子句使用 would + 原形。"),
        ("If they had checked the address, they ____ the wrong building.", "wouldn't have entered", ["won't enter", "wouldn't enter", "didn't enter"], "第三條件句談過去未發生的條件與結果：would have + 過去分詞。"),
        ("If we had booked earlier, we ____ cheaper seats.", "would have found", ["will find", "would find", "found"], "過去沒有提早訂票，假設結果用 would have found。"),
        ("If Leo had charged his phone, he ____ the emergency call.", "would have received", ["will receive", "would receive", "received"], "第三條件句表示過去未實現的假設結果。"),
        ("If the driver had slowed down, the car ____ the sign.", "would have avoided", ["will avoid", "would avoid", "avoided"], "if + had + p.p. 對應 would have + p.p.。"),
        ("If I had saved the file, I ____ all my edits.", "wouldn't have lost", ["won't lose", "wouldn't lose", "didn't lose"], "過去沒存檔造成已發生的結果，使用第三條件句。"),
        ("If they had left before rush hour, they ____ on time.", "would have arrived", ["will arrive", "would arrive", "arrived"], "假設過去提早離開，結果需用 would have arrived。"),
        ("If Nora had read the label, she ____ the wrong medicine.", "wouldn't have taken", ["won't take", "wouldn't take", "didn't take"], "對過去的反事實推測用 would not have + 過去分詞。"),
        ("If the alarm had worked, we ____ the flight.", "would have caught", ["will catch", "would catch", "caught"], "過去沒有趕上飛機的假設原因，結果用 would have caught。"),
        ("If Sam had accepted the transfer, he ____ in Singapore now.", "would be working", ["will work", "would have worked", "worked"], "過去條件影響現在結果，屬混合條件句；現在結果用 would + be + V-ing。"),
        ("If I had taken that course, I ____ these calculations more easily now.", "would understand", ["will understand", "would have understood", "understood"], "過去未修課造成現在不熟悉，混合條件句現在結果用 would understand。"),
        ("If she weren't allergic to cats, she ____ one when she was younger.", "would have adopted", ["will adopt", "would adopt", "adopted"], "現在的過敏狀態解釋過去沒有領養；過去結果用 would have + p.p.。"),
        ("If the bridge had been repaired, commuters ____ this longer route today.", "wouldn't be taking", ["won't take", "wouldn't have taken", "didn't take"], "過去未修橋影響今日行程，現在進行中的結果用 would be taking。"),
        ("If Mark were more careful, he ____ his keys yesterday.", "wouldn't have forgotten", ["won't forget", "wouldn't forget", "didn't forget"], "現在的性格假設解釋過去結果，使用混合條件句 would have forgotten。"),
        ("If we had chosen the earlier train, we ____ at the conference now.", "would be", ["will be", "would have been", "were"], "過去選擇影響現在所在地，使用 would be。"),
        ("If Tina had studied architecture, she ____ buildings for a living now.", "would design", ["will design", "would have designed", "designed"], "過去未選的科系影響現在職業，現在結果用 would design。"),
        ("If the team were better prepared, they ____ the deadline last Friday.", "would have met", ["will meet", "would meet", "met"], "現在的準備狀態假設解釋過去未達期限，使用 would have met。"),
    ]
    return _rows([(f"情境填空：{p}", a, d, e) for p, a, d, e in data])


def te_form():
    data = [
        ("友達に丁寧に頼みます：「窓を____ください。」", "開けて", ["開けます", "開けた", "開けない"], "開ける是る動詞，て形為開けて；てください用來提出請求。"),
        ("先生に頼みます：「この漢字を____ください。」（書く）", "書いて", ["書きて", "書いた", "書いてる"], "五段動詞く通常變成いて；書く的て形是書いて。"),
        ("店員に頼みます：「少し____ください。」（待つ）", "待って", ["待ちて", "待った", "待つて"], "五段動詞つ變成って；待つ的て形是待って。"),
        ("先生に頼みます：「ここに名前を____ください。」（書く）", "書いて", ["書って", "書きて", "書いた"], "書く屬く結尾五段動詞，て形是書いて。"),
        ("友達に頼みます：「その写真を____ください。」（見せる）", "見せて", ["見せって", "見せた", "見せます"], "見せる是る動詞，去る加て，形成見せて。"),
        ("醫生叮嚀：「毎日この薬を____ください。」（飲む）", "飲んで", ["飲みて", "飲んだ", "飲んでる"], "五段動詞む變成んで；飲む的て形是飲んで。"),
        ("家人提醒：「靴を____から入ってね。」（脱ぐ）", "脱いで", ["脱ぎて", "脱いだ", "脱ぐて"], "五段動詞ぐ變成いで；脫鞋後接下一個動作。"),
        ("同事請你：「この資料を____ください。」（コピーする）", "コピーして", ["コピーすて", "コピーした", "コピーします"], "する動詞的て形是して；コピーする變成コピーして。"),
        ("朋友提議：「駅で____から、一緒に行こう。」（会う）", "会って", ["会いて", "会った", "会います"], "会う是う結尾五段動詞，て形為って。"),
        ("老師請大家：「教科書を____ください。」（持つ）", "持って", ["持ちて", "持った", "持つて"], "つ結尾的五段動詞變成って；てください表示請求。"),
        ("出門前的順序是先洗臉再吃早餐：「顔を____、朝ごはんを食べます。」", "洗って", ["洗いて", "洗った", "洗いますて"], "動作依序連接時用て形；洗う的て形是洗って。"),
        ("描述現在正在讀書：「今、本を____います。」（読む）", "読んで", ["読みて", "読んだ", "読むて"], "Vて + います表示正在進行；読む的て形是読んで。"),
        ("詢問可否拍照：「ここで写真を____もいいですか。」", "撮って", ["撮りて", "撮った", "撮るて"], "Vて + もいいですか用來詢問許可；撮る變成撮って。"),
        ("館內禁止事項：「ここで食べ____はいけません。」", "て", ["た", "ない", "ます"], "Vてはいけません表示禁止；食べる的て形接てはいけません。"),
        ("朋友正在等公車：「バスを____います。」（待つ）", "待って", ["待ちて", "待った", "待つて"], "Vて + います描述持續動作；待つ的て形為待って。"),
        ("老師要求先打開書本：「本を____ください。」（開く）", "開いて", ["開きて", "開いた", "開くて"], "く結尾一般變成いて；開く的て形是開いて。"),
        ("小心提醒：「走ると危ないので、ゆっくり____ください。」（歩く）", "歩いて", ["歩きて", "歩った", "歩くて"], "歩く是く結尾五段動詞，て形是歩いて。"),
        ("餐廳裡請求：「メニューを____ください。」（持ってくる）", "持ってきて", ["持ってきって", "持ってきた", "持ってくるて"], "くる的て形是きて；前面的持つ變成持って。"),
        ("日記描述：「朝起きて、シャワーを____、学校へ行きました。」（浴びる）", "浴びて", ["浴びって", "浴びた", "浴びますて"], "浴びる是る動詞，去る加て；多個動作可用て形連接。"),
        ("朋友請求：「もう一度ゆっくり____ください。」（話す）", "話して", ["話してる", "話した", "話すて"], "す結尾五段動詞的て形是して；話す變成話して。"),
        ("描述雨中狀態：「彼は傘を____います。」（持つ）", "持って", ["持ちて", "持った", "持つて"], "持つ變成持って，持っている表示持有／拿著。"),
        ("客人請求：「水を____ください。」（持ってくる）", "持ってきて", ["持ってくて", "持ってきた", "持ってきますて"], "くる的て形是きて，持つ的て形是持って。"),
        ("鼓勵朋友：「心配しないで、先生に____みて。」（聞く）", "聞いて", ["聞きて", "聞いた", "聞くて"], "聞く的て形是聞いて；Vてみる表示試著做。"),
        ("課堂規定：「試験中、隣の人と____はいけません。」（話す）", "話して", ["話し", "話した", "話します"], "禁止句型為Vてはいけません；話す變成話して。"),
        ("描述正在做飯：「母は台所で料理を____います。」（作る）", "作って", ["作りて", "作った", "作るて"], "作る是る結尾五段動詞，て形為作って。"),
        ("出門前請求：「電気を____ください。」（消す）", "消して", ["消してる", "消した", "消すて"], "消す屬す結尾動詞，て形是消して。"),
        ("朋友問能否使用：「このペンを____もいいですか。」（使う）", "使って", ["使いて", "使った", "使うて"], "使用許可用Vて + もいいですか；使う變成使って。"),
        ("老師說：「名前を書いてから、答案を____ください。」（出す）", "出して", ["出してる", "出した", "出すて"], "出す的て形為出して，用於連接先後動作。"),
        ("描述正在看電視：「子どもたちはアニメを____います。」（見る）", "見て", ["見って", "見た", "見ますて"], "見る是る動詞，去る加て，見ている表示正在看。"),
        ("旅館告示：「部屋でたばこを吸っ____はいけません。」", "て", ["た", "ない", "ます"], "吸う的て形是吸って，後接はいけません表示禁止。"),
        ("朋友請求：「ここで少し____ください。」（休む）", "休んで", ["休みて", "休んだ", "休むて"], "む結尾五段動詞變成んで；休む的て形是休んで。"),
        ("同事請求：「この箱を____ください。」（運ぶ）", "運んで", ["運びて", "運んだ", "運ぶて"], "ぶ結尾五段動詞變成んで；運ぶ的て形是運んで。"),
        ("描述穿著：「今日は青いシャツを____います。」（着る）", "着て", ["着って", "着た", "着ますて"], "着る是る動詞，て形為着て；着ています表示穿著狀態。"),
        ("朋友請你：「駅に着いたら、私に電話を____ください。」（する）", "して", ["すて", "した", "しますて"], "する的て形是して，接てください構成請求。"),
        ("動作順序：「窓を____、部屋の空気を入れ替えました。」（開ける）", "開けて", ["開けって", "開けた", "開けますて"], "開ける是る動詞，て形是開けて，用來連接動作。"),
        ("描述正在下雨：「外で雨が____います。」（降る）", "降って", ["降りて", "降った", "降るて"], "降る的て形為降って；Vて + います表示正在下雨。"),
        ("請求朋友：「その本を私に____ください。」（貸す）", "貸して", ["貸してる", "貸した", "貸すて"], "貸す的て形是貸して，接ください提出請求。"),
        ("朋友提議一起走：「駅まで一緒に____、そのあと喫茶店へ行こう。」（行く）", "行って", ["行いて", "行きて", "行った"], "行く是特殊例外，て形是行って，不是行いて。"),
        ("描述現在正在學日文：「私は今、日本語を____。」（勉強する）", "勉強しています", ["勉強すています", "勉強したいます", "勉強しますて"], "する變成して；勉強しています表示正在學習。"),
        ("旅遊時拜託朋友：「記念に写真を____ください。」（撮る）", "撮って", ["撮りて", "撮った", "撮るて"], "撮る是る結尾五段動詞，て形為撮って；てください提出請求。"),
    ]
    return _rows([(f"情境：{p}", a, d, e) for p, a, d, e in data])


def wa_ga():
    data = [
        ("朋友問「誰が今日の発表をしますか」。你回答：「山田さん____します。」", "が", ["は", "を", "で"], "回答誰做這件事時，新的主語資訊用が標示。"),
        ("大家已知道在談這家店，你補充它的咖啡很好喝：「この店____コーヒーがおいしいです。」", "は", ["が", "を", "で"], "已知話題「這家店」用は提出，後面說明它的特色。"),
        ("朋友已知道你在談自己的傘，你接著補充：「この傘____私のです。」", "は", ["が", "を", "で"], "已知的傘作為談論主題時用は。"),
        ("朋友問「何が聞こえますか」。你回答：「鳥の声____聞こえます。」", "が", ["は", "を", "で"], "聞こえる前面的感知對象通常用が。"),
        ("你在比較早晚的習慣：「朝____コーヒーを飲みますが、夜はお茶を飲みます。」", "は", ["が", "を", "に"], "早上與晚上形成對比，時間主題用は。"),
        ("朋友問「誰が窓を開けましたか」。你回答：「妹____開けました。」", "が", ["は", "を", "で"], "回答誰做了動作，指出的新主語用が。"),
        ("聊到京都這個話題，你說那裡秋天很美：「京都____秋がきれいです。」", "は", ["が", "を", "で"], "京都是已提出的話題，用は帶出描述。"),
        ("老師問「どれがあなたのノートですか」。你回答：「青いノート____私のです。」", "が", ["は", "を", "で"], "回答哪一本是你的，焦點資訊用が標出。"),
        ("談論弟弟的愛好：「弟____サッカーが好きです。」", "は", ["が", "を", "で"], "弟弟作為句子的話題，用は；喜好對象用が。"),
        ("剛到車站時朋友問「誰がもう来ていますか」。你回答：「先生____もう来ています。」", "が", ["は", "を", "に"], "回答誰已經到了時，焦點主語用が。"),
        ("介紹這間房子的特色：「この部屋____窓が大きいです。」", "は", ["が", "を", "で"], "以房間為話題，再說它的窗戶很大，用は。"),
        ("朋友問「何が一番大切ですか」。你回答：「健康____一番大切です。」", "が", ["は", "を", "で"], "回答何者最重要時，焦點名詞用が。"),
        ("比較兩家店：「A店は安いですが、B店____料理がおいしいです。」", "は", ["が", "を", "に"], "B店與A店形成對比時用は。"),
        ("朋友問「誰がこのケーキを作りましたか」。你回答：「母____作りました。」", "が", ["は", "を", "で"], "問句詢問動作者，回答的新焦點用が。"),
        ("談到週末的安排：「土曜日____図書館で勉強します。」", "は", ["が", "を", "で"], "把星期六作為話題時可以用は提出。"),
        ("朋友問「どの色が好きですか」。你回答：「私は青____好きです。」", "が", ["は", "を", "で"], "好き的對象用が；青が好きです是標準搭配。"),
        ("描述新買的手機：「このスマホ____カメラがとても便利です。」", "は", ["が", "を", "で"], "以手機為主題說明其相機功能，用は。"),
        ("房間突然很安靜，朋友問「何が起きましたか」。你回答：「電気____消えました。」", "が", ["は", "を", "で"], "描述新發生的事情時，事件主體常用が。"),
        ("介紹自己的家鄉：「私の町____海が近いです。」", "は", ["が", "を", "で"], "家鄉是句子話題，用は；海是近的對象，用が。"),
        ("店員問「どなたが予約しましたか」。你回答：「私____予約しました。」", "が", ["は", "を", "で"], "回答誰預約，將自己作為焦點主語用が。"),
        ("談論新老師：「新しい先生____説明が分かりやすいです。」", "は", ["が", "を", "に"], "新老師作為談論話題用は，說明是容易懂的。"),
        ("朋友問「何が机の上にありますか」。你回答：「辞書____あります。」", "が", ["は", "を", "で"], "存在句回答有什麼時，新出現的存在物用が。"),
        ("談論你的狗：「うちの犬____人が来るとよく吠えます。」", "は", ["が", "を", "に"], "狗作為已知主題用は，後面描述牠的習慣。"),
        ("朋友問「誰が英語を教えていますか」。你回答：「鈴木先生____教えています。」", "が", ["は", "を", "で"], "回答誰正在教時，指出新主語用が。"),
        ("描述咖哩的特點：「このカレー____少し辛いです。」", "は", ["が", "を", "で"], "咖哩作為話題，後面描述它的味道，用は。"),
        ("朋友問「何が一番難しかったですか」。你回答：「最後の問題____難しかったです。」", "が", ["は", "を", "で"], "回答哪個最難時，焦點名詞用が。"),
        ("比較兩個季節：「春は暖かいです。冬____雪が降ります。」", "は", ["が", "を", "で"], "冬與春形成對比，使用は標示對比主題。"),
        ("打開禮物後朋友問「誰からのプレゼントですか」。你回答：「祖母____くれました。」", "が", ["は", "を", "で"], "在回答中指出送禮的人是焦點，用が。"),
        ("談到這家旅館：「このホテル____駅から近くて便利です。」", "は", ["が", "を", "に"], "旅館是已知談論對象，用は提出其特點。"),
        ("朋友問「どの席が空いていますか」。你回答：「あそこの席____空いています。」", "が", ["は", "を", "で"], "回答哪個位子空著，焦點用が。"),
        ("談論哥哥的工作：「兄____東京の病院で働いています。」", "は", ["が", "を", "で"], "兄作為談話主題時用は。"),
        ("聞到香味，朋友問「何がいい匂いですか」。你回答：「焼きたてのパン____いい匂いです。」", "が", ["は", "を", "で"], "感官評價的焦點對象用が。"),
        ("介紹今天的天氣：「今日は風____強いです。」", "は", ["が", "を", "で"], "把風作為描述焦點，可用が標出強的對象。"),
        ("朋友問「誰がこの歌を歌いましたか」。你回答：「クラス全員____歌いました。」", "が", ["は", "を", "で"], "回答實際演唱者時用が標示新主語。"),
        ("對比兩種交通方式：「バスは安いですが、電車____速いです。」", "は", ["が", "を", "で"], "電車與巴士作對比時用は。"),
        ("朋友問「何が足りませんか」。你回答：「時間____足りません。」", "が", ["は", "を", "で"], "足りない的主體／不足項目通常用が。"),
        ("談論你的手機：「私の携帯電話____古いですが、まだ使えます。」", "は", ["が", "を", "で"], "手機是已知主題，用は介紹狀態。"),
        ("朋友問「どの料理がおすすめですか」。你回答：「魚料理____おすすめです。」", "が", ["は", "を", "に"], "指出推薦的焦點菜色時用が。"),
        ("談到妹妹：「妹____ピアノが上手です。」", "は", ["が", "を", "で"], "妹妹是句子主題用は；擅長的對象用が。"),
        ("朋友問「誰が先に着きましたか」。你回答：「田中さん____先に着きました。」", "が", ["は", "を", "に"], "回答誰先到達，焦點主語用が。"),
    ]
    return _rows([(f"情境填空：{p}", a, d, e) for p, a, d, e in data])


def particles_ni_de_wo():
    data = [
        ("毎朝7時____起きます。", "に", "に標記具體時間點。"), ("図書館____日本語を勉強します。", "で", "で標記動作發生的場所。"),
        ("駅____友達に会いました。", "で", "相遇這個動作發生在車站，用で標記場所。"), ("来月、日本____行きます。", "に", "に標記移動的目的地。"),
        ("私は毎晩本____読みます。", "を", "を標記閱讀的直接受詞。"), ("日曜日____映画を見ました。", "に", "具體星期日期可用に標記時間。"),
        ("バス____学校へ行きます。", "で", "で標記交通工具或手段。"), ("机の上____本があります。", "に", "に標記物品存在的位置。"),
        ("公園____子どもたちが遊んでいます。", "で", "遊玩是動作，動作場所用で。"), ("先生____質問をしました。", "に", "に標記提問的對象。"),
        ("水____コーヒーを作ります。", "で", "で可標記製作時使用的材料或手段。"), ("毎週月曜日____会議があります。", "に", "に標記固定發生的時間點。"),
        ("友達____手紙を書きました。", "に", "に標記信件寄送或寫給的對象。"), ("教室____先生がいます。", "に", "に標記人或物存在的位置。"),
        ("空港____飛行機に乗ります。", "で", "搭乘動作發生的場所用で。"), ("午後、病院____行きます。", "に", "に標記移動目的地。"),
        ("りんご____二つ買いました。", "を", "を標記購買的直接受詞。"), ("はさみ____紙を切ります。", "で", "で標記使用的工具。"),
        ("部屋____猫が寝ています。", "で", "睡覺是動作，強調動作場所時用で。"), ("先生____日本語を習っています。", "に", "に標記學習的來源／教導者。"),
        ("駅____七時に集合しましょう。", "で", "集合這個活動發生的場所用で；時間另以七時標記。"), ("レストラン____昼ご飯を食べました。", "で", "吃飯動作發生的地點用で。"),
        ("映画____見に行きます。", "を", "を標記觀看的對象；見に行く表示去看電影。"), ("来週の火曜日____試験を受けます。", "に", "に標記特定日期。"),
        ("自転車____川まで行きました。", "で", "で標記移動工具。"), ("壁____大きな時計が掛かっています。", "に", "に標記物品掛著的位置。"),
        ("毎朝、公園____犬と散歩します。", "で", "散步動作發生在公園，用で標記場所。"), ("スーパー____野菜を買います。", "で", "購買動作發生在超市，用で標記場所。"),
        ("妹____プレゼントをあげました。", "に", "に標記贈送的對象。"), ("郵便局____荷物を出しました。", "で", "寄送動作發生的場所用で。"),
        ("午後三時____会いましょう。", "に", "に標記約定的具體時間。"), ("ノート____大切なことを書きます。", "に", "に標記書寫內容附著的媒介／表面。"),
        ("先生____資料を渡しました。", "に", "に標記交付資料的對象。"), ("海____泳ぎました。", "で", "游泳動作發生在海裡，用で。"),
        ("ケーキ____食べました。", "を", "を標記吃的直接受詞。"), ("駅前____新しい店があります。", "に", "に標記店存在的位置。"),
        ("電車____東京から大阪まで行きます。", "で", "で標記使用的交通工具。"), ("母____電話をかけました。", "に", "に標記打電話的對象。"),
        ("毎年8月____祭りがあります。", "に", "に標記每年固定發生的月份。"), ("庭____花を植えました。", "に", "植栽放置／種入的位置用に。"),
    ]
    # Adjust a few distractor sets so all four choices are unique and the target is present.
    choices = ["に", "で", "を", "へ"]
    notes = []
    for p, answer, explanation in data:
        if answer not in choices:
            choices_local = [answer, "に", "で", "を"]
        else:
            choices_local = choices
        notes.append((f"情境填空：{p.replace('____', '____')}", answer,
                      [x for x in choices_local if x != answer][:3], explanation))
    return _rows(notes)


def build_all():
    return {
        "現在完成式": present_perfect(),
        "時間介系詞": time_prepositions(),
        "條件句": conditionals(),
        "て形變化": te_form(),
        "は與が": wa_ga(),
        "助詞": particles_ni_de_wo(),
    }
