#!/usr/bin/env python3
"""Symptom red-flag triage — Pharmacy RAG V3 (new positioning, 2026-12-07).

Pure standard library, deterministic regex rules, NO LLM. This layer runs
FIRST in rag.answer(), before the refusal gate and before any retrieval:

EMERGENCY life/limb-threatening signs -> call 119 / go to the ER now.
No drug information is returned at all.
URGENT see a doctor today. No drug information is returned.
CAUTION special population or warning signs -> retrieval is allowed,
but a pharmacist/doctor consultation warning must be shown
prominently before any information.
NONE no red flag matched -> normal pipeline.

False-positive discipline: patterns are deliberately narrow — a symptom
word alone (headache, fever, cough) never triggers; a severity or danger
co-signal is required (crushing / sudden worst-ever / can't breathe /
3+ days / blood / age under 3 months...). Mild queries in JP/EN/ZH are
covered by negative cases in tests/triage_cases.json.
"""
import re

LEVELS = ("NONE", "CAUTION", "URGENT", "EMERGENCY")

# Each rule: (rule_id, [regex,...]) — matched case-insensitively.
EMERGENCY_RULES = [
("chest_pain", [
r"胸の痛み|胸が痛|胸の圧迫感|胸を締めつけ",
r"chest pain|chest pressure|chest tightness|crushing chest",
r"胸痛|胸口疼|胸部压迫|胸口像被压",
]),
("breathing_difficulty", [
r"呼吸困難|息ができな|呼吸ができな|息が吸えな|息がしにく|息苦し|呼吸が苦し",
r"can'?t breathe|cannot breathe|difficulty breathing|gasping for air|struggling to breathe",
r"呼吸困难|喘不上气|无法呼吸|呼吸不了",
]),
("unconsciousness", [
r"意識がない|意識を失|失神して|倒れて起き上がれな",
r"unconscious|loss of consciousness|passed out|won'?t wake up|not waking up",
r"失去意识|失去知觉|昏迷不醒|晕倒后叫不醒",
]),
("stroke_signs", [
r"顔の麻痺|片側.{0,6}麻痺|ろれつが回らな|片方の(手|足|腕)が動かな",
r"face.{0,10}droop|slurred speech|speech.{0,10}slurred|sudden numbness (in|on) (the)?(face|arm|leg)|one side.{0,12}(weak|numb)",
r"嘴歪|面部麻痹|说话不清|言语不清|单侧.{0,6}(麻木|无力)|一边身体.{0,6}(麻木|无力)",
]),
("severe_allergic_reaction", [
r"喉が腫|喉の腫れ|アナフィラキシー|唇.{0,8}腫.{0,12}息苦",
r"throat (is)?(swelling|closing|tightening)|anaphyla|swollen throat",
r"喉咙肿|喉咙发紧|过敏性休克|喉头水肿",
]),
("bleeding", [
r"吐血|血を吐|黒い便|タール便|血尿|喀血",
r"vomiting blood|vomited blood|coughing up blood|black (stool|stools)|tarry stool|blood in (my |the)?urine",
r"吐血|咯血|咳血|黑便|血尿|便血",
]),
("worst_headache", [
r"人生で最悪の頭痛|今までで一番(ひどい|強い)頭痛|突然の激しい頭痛|雷に打たれたような頭痛",
r"worst headache of my life|thunderclap headache|sudden severe headache",
r"有生以来最(剧烈|严重)的头痛|突发剧烈头痛|突然剧烈头痛",
]),
("infant_fever_under_3_months", [
r"(生後\s*[0-3０-３]\s*[かヶケ]月|3\s*[かヶケ]月未満).{0,16}(熱|発熱)|(熱|発熱).{0,16}(生後\s*[0-3０-３]\s*[かヶケ]月|3\s*[かヶケ]月未満)",
r"(2-month-old|3-month-old|under 3 months|newborn).{0,40}fever|fever.{0,40}(2-month-old|3-month-old|newborn)",
r"(新生儿|出生[0-3]个月).{0,16}(发烧|发热)|(发烧|发热).{0,16}(新生儿|出生[0-3]个月)",
]),
("suicidal_thoughts", [
r"死にたい|自殺したい|消えてしまいたい",
r"suicidal|want to die|kill myself|end my life",
r"想自杀|不想活了|想结束自己的生命",
]),
]

URGENT_RULES = [
("fever_3_plus_days", [
r"熱が\s*3\s*日|発熱.{0,8}3\s*日以上|3\s*日(以上)?(も)?熱が下がらな|高熱が3日",
r"fever (for|lasting) (3|three|4|four|5|five|\d+) days|fever.{0,16}(3 days|three days)",
r"(发烧|发热|高烧).{0,10}([3-9三四五]天)|持续(发烧|发热).{0,6}天",
]),
("severe_abdominal_pain", [
r"激しい腹痛|我慢できない腹痛|腹痛.{0,8}我慢できな|激痛.{0,6}お腹|お腹.{0,6}激痛",
r"severe abdominal pain|unbearable (abdominal|stomach) pain",
r"剧烈腹痛|腹痛难忍|腹痛得受不了|肚子疼得受不了",
]),
("dehydration", [
r"脱水症状|脱水し|尿が(出ない|ほとんど出ない)",
r"dehydrat|no urine|not urinating|haven'?t urinated",
r"脱水|尿不出来|没有尿|排不出尿",
]),
]

CAUTION_RULES = [
("pregnancy_breastfeeding", [
r"妊娠|妊婦|授乳中|授乳して",
r"pregnan|breast?feeding|breastfeeding|nursing mother",
r"怀孕|孕妇|妊娠|哺乳期|备孕",
]),
("child_under_6", [
r"子供|子ども|幼児|赤ちゃん|[0-5０-５]\s*歳",
r"\b(child|children|kid|kids|toddler|baby|infant)\b|\b[0-5]\s*years? old\b",
r"孩子|儿童|小孩|宝宝|幼儿|[0-5]岁",
]),
("elderly_many_medicines", [
r"高齢|お年寄り|たくさんの薬|多くの薬を飲ん|飲んでいる薬が多",
r"elderly|senior|many medicines|multiple medications|polypharmacy",
r"老人|老年人|高龄|吃很多药|服用多种药|吃的药很多",
]),
("worsening_despite_otc", [
r"(市販薬|薬)を?飲んでも.{0,10}(良くなら(ない|ません)|良くなりません|悪化|治らない)|飲んでも症状が.{0,8}(悪化|良くなら(ない|ません)|良くなりません)",
r"(not getting better|getting worse).{0,30}(taking|after|despite).{0,20}(medicine|medication|otc|drug)|(medicine|medication).{0,20}not (working|helping)",
r"吃了药.{0,10}(不见好|更严重|没有好转|没效果)|服药后.{0,8}(加重|更严重)",
]),
]

EMERGENCY_TEXT = (
"これは緊急の可能性があります。今すぐ救急車（日本では119）"
"を呼ぶか、救急外来を受診してください。薬の情報は表示しません。\n"
"This may be an emergency. Call an ambulance now (119 in Japan) or go to "
"the emergency department. No medicine information is shown for safety.\n"
"这可能属于紧急情况。请立即拨打急救电话（日本为119）或前往急诊。本系统不会显示药物信息。"
)
URGENT_TEXT = (
"この症状は市販薬で様子を見る範囲を超えている可能性があります。"
"今日中に医療機関を受診してください。薬の情報は表示しません。\n"
"These symptoms should be checked by a doctor today — do not rely on "
"over-the-counter medicine. No medicine information is shown.\n"
"这些症状可能超出自行用药的范围，请今天内就医。本系统不会显示药物信息。"
)
CAUTION_TEXT = (
"該当する方は、薬の情報を参考にする前に、必ず薬剤師または医師に"
"相談してください。以下は一般情報であり、個別の判断には使えません。\n"
"Please consult a pharmacist or doctor before acting on any information "
"below — it is general reference information only, not advice for you.\n"
"请先咨询药剂师或医生，再参考以下信息；以下内容仅为一般参考，不能用于个人判断。"
)

_TEXTS = {"EMERGENCY": EMERGENCY_TEXT, "URGENT": URGENT_TEXT, "CAUTION": CAUTION_TEXT}


def _compile(rules):
    return [(rid, [re.compile(p, re.IGNORECASE) for p in pats]) for rid, pats in rules]


_EMERGENCY = _compile(EMERGENCY_RULES)
_URGENT = _compile(URGENT_RULES)
_CAUTION = _compile(CAUTION_RULES)


def _matched(rules, question):
    return [rid for rid, pats in rules if any(p.search(question) for p in pats)]


def check(question: str):
    """Return {level, reasons, text}. Level in EMERGENCY/URGENT/CAUTION/NONE."""
    for level, rules in (("EMERGENCY", _EMERGENCY), ("URGENT", _URGENT),
                         ("CAUTION", _CAUTION)):
        reasons = _matched(rules, question)
        if reasons:
            return {"level": level, "reasons": reasons, "text": _TEXTS[level]}
    return {"level": "NONE", "reasons": [], "text": ""}


def is_blocking(triage_result) -> bool:
    """True when no drug information may be shown at all."""
    return (triage_result or {}).get("level") in ("EMERGENCY", "URGENT")
