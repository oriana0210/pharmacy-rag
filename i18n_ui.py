#!/usr/bin/env python3
"""Static UI strings in three languages — Pharmacy Guide Japan
(2026-12-10).

Every chrome string of the Streamlit app (hero, warning banner, tabs,
guide text, input/button labels, product-card field labels, safety
rules, footer captions) lives here in Japanese / English / Chinese.
The translations are human-written for this UI; Japanese is the
original language of the PMDA (Pharmaceuticals and Medical Devices
Agency) insert text. Only the *product insert fields* are machine
translated at runtime (see translate.py), always with the
machine-translation notice below and the Japanese original attached.

Language codes: "jp" (日本語), "en" (English), "zh" （中文）.
The pharmacist communication card is NOT in this dictionary on purpose:
it is always rendered in Japanese (it is shown to a Japanese
pharmacist); the UI adds a one-line gloss in the selected language
(``pharmacist_gloss``).
"""

LANGS = ("en", "jp", "zh")

# Exact machine-translation notices (user-specified wording for zh/en).
MT_NOTICE = {
    "zh": "本段为机器翻译，仅供参考。药品信息以 PMDA 日文原文为准。",
    "en": ("Machine translation — for reference only. The Japanese PMDA "
           "original is authoritative."),
    "jp": "機械翻訳です。参考情報としてご覧ください。正式な情報はPMDAの日本語原文でご確認ください。",
}

# Shown when every translation provider fails: the Japanese original is
# displayed instead. One combined trilingual string, used in all modes.
MT_UNAVAILABLE = (
    "Translation unavailable right now — showing the Japanese original, "
    "which is authoritative. / 机器翻译暂时不可用——以下显示日文原文，"
    "以原文为准。 / 機械翻訳は現在利用できません。日本語の原文を表示"
    "しています（原文が正式な情報です）。"
)

UI = {
    "en": {
        "lang_label": "Language / 言語 / 语言",
        "hero_eyebrow": ("For foreign users in Japan · Symptom Search · "
                         "Reference Only / 在日外国人のための症状検索・参考情報 / "
                         "面向在日外国人 · 症状检索 · 仅供参考"),
        "hero_title": "Pharmacy Guide Japan",
        "hero_subtitle": (
            "A symptom search tool for foreign users in Japan. Type your "
            "symptoms in English, Chinese or Japanese and see which "
            "categories of medicine are registered in Japan, where they "
            "are obtained, and the official general information — as a "
            "reference to prepare your visit to a pharmacy or hospital."),
        "warning": (
            "Reference only — not medical guidance. This tool does not "
            "diagnose and does not recommend medicine for you. Always "
            "confirm with a pharmacist or doctor."),
        "tab_symptom": "Symptom search",
        "tab_qa": "Pharmacy Q&A",
        "tab_agent": "Agent (tool calling)",
        "symptom_guide": "Describe your symptoms in your own words.",
        "symptom_label": "Symptoms",
        "symptom_placeholder": "e.g. I have a headache and a fever",
        "symptom_search_button": "Search by symptom",
        "no_match": ("No matching symptom category found — please "
                     "consult a pharmacist directly."),
        "how_to_obtain_label": "How to obtain",
        "escalation_label": "If it gets worse",
        "pharmacist_heading": "Show this to the pharmacist",
        "pharmacist_gloss": ("This card is in Japanese on purpose — it "
                             "is the sentence you show the pharmacist."),
        "field_indications": "Indications",
        "field_dosage": "Label dosage (from the package insert)",
        "field_more_title": "Contraindications, cautions, side effects (package insert)",
        "field_contraindications": "Contraindications",
        "field_cautions": "Cautions",
        "field_side_effects": "Side effects",
        "field_interactions": "Interactions",
        "field_storage": "Storage",
        "original_label": "Japanese original (PMDA official text)",
        "official_label": "Official Japanese text (PMDA package insert)",
        "source_label": "Source (PMDA official package insert)",
        "insert_revision_label": "Insert revision",
        "products_showing": ("{total} PMDA products in this category — "
                             "showing the first {shown}."),
        "pmda_count_caption": (
            "Per-product package-insert data: {count} official PMDA "
            "products are included (the ◆ cards above, each labelled "
            "pharmacist-review-pending); products not mapped to a "
            "symptom category are searchable by name in the Agent tab."),
        "disclaimer": (
            "Reference only — not medical guidance. This tool matches "
            "your words to categories of general drug information "
            "registered in Japan; it does not diagnose and does not "
            "recommend medicine for you. Please confirm with a "
            "pharmacist or doctor."),
        "qa_guide": (
            "Pharmacy-service and general over-the-counter drug "
            "information, answered from the knowledge base with "
            "citations. Personal diagnosis and dosage questions are "
            "refused by design."),
        "qa_mode_label": "Retrieval mode",
        "qa_mode_tfidf": "TF-IDF",
        "qa_mode_auto": "Auto (Embedding if available, else TF-IDF)",
        "qa_label": "Ask a question",
        "qa_placeholder": "e.g. Can I buy it without a prescription?",
        "qa_search_button": "Search",
        "agent_guide": (
            "Tool-calling demo: the agent works through the tools "
            "triage_check → search_symptoms → get_pmda_products → "
            "get_kb_entry and shows its call trace as-is. For red-flag "
            "symptoms no tool other than triage_check is ever called."),
        "agent_label": "Ask the agent",
        "agent_placeholder": ("e.g. I have a headache and a fever, what "
                              "can I get at a pharmacy?"),
        "agent_run_button": "Run agent",
        "tool_trace_heading": "Tool trace",
        "safety_title": "Safety rules",
        "safety_body": (
            "- Symptom input always passes red-flag triage first. At the "
            "emergency / same-day-visit level, no drug information is "
            "shown at all.\n"
            "- Symptom-search results are candidate categories — not a "
            "diagnosis and not a recommendation.\n"
            "- Every answer and card shows its source. Per-product "
            "insert data covers {count} products transcribed from the "
            "official PMDA pages, all shown with the "
            "\"pharmacist review pending\" label and a source link.\n"
            "- The Agent tab enforces the same order: triage_check runs "
            "first, and at the emergency / same-day-visit level the run "
            "ends without calling any other tool.\n"
            "- Personal medical questions such as diagnosis or dosage "
            "are declined for safety, with guidance to consult a "
            "pharmacist or doctor."),
    },
    "jp": {
        "lang_label": "Language / 言語 / 语言",
        "hero_eyebrow": ("For foreign users in Japan · Symptom Search · "
                         "Reference Only / 在日外国人のための症状検索・参考情報 / "
                         "面向在日外国人 · 症状检索 · 仅供参考"),
        "hero_title": "Pharmacy Guide Japan / 薬局ガイド",
        "hero_subtitle": (
            "在日外国人のための症状検索ツールです。症状を英語・中国語・"
            "日本語で入力すると、日本で登録されている医薬品のカテゴリ、"
            "入手できる場所、公式の一般情報を確認できます。薬局や病院へ"
            "行く前の参考情報としてご利用ください。"),
        "warning": (
            "参考情報のみ：本ツールは診断や個別の推奨はしません。"
            "必ず薬剤師・医師にご確認ください。"),
        "tab_symptom": "症状から探す",
        "tab_qa": "薬局サービス・薬の情報",
        "tab_agent": "Agent（ツール呼び出し）",
        "symptom_guide": "症状を自分の言葉で入力してください。",
        "symptom_label": "症状",
        "symptom_placeholder": "例：頭が痛くて熱があります",
        "symptom_search_button": "症状で検索",
        "no_match": ("該当する症状カテゴリが見つかりませんでした。"
                     "薬剤師へ直接ご相談ください。"),
        "how_to_obtain_label": "入手方法",
        "escalation_label": "悪化したら",
        "pharmacist_heading": "薬剤師に見せる一言",
        "pharmacist_gloss": ("このカードは薬剤師に見せるためのものなので、"
                             "日本語のまま表示しています。"),
        "field_indications": "効能・効果",
        "field_dosage": "用法・用量（添付文書の記載）",
        "field_more_title": "禁忌・注意・副作用（添付文書）",
        "field_contraindications": "してはいけないこと",
        "field_cautions": "使用上の注意",
        "field_side_effects": "副作用",
        "field_interactions": "飲み合わせ",
        "field_storage": "保管",
        "original_label": "日本語原文（PMDA公式）",
        "official_label": "公式原文（PMDA添付文書）",
        "source_label": "出典（PMDA公式の電子添付文書）",
        "insert_revision_label": "改訂",
        "products_showing": ("このカテゴリの PMDA 製品は全 {total} 件 — "
                             "上位 {shown} 件を表示しています。"),
        "pmda_count_caption": (
            "逐个产品的说明书数据：已收录 {count} 个 PMDA 官方产品"
            "（见上方 ◆ 卡片，均标注“药剂师审核未了”）；未映射到症状"
            "类别的产品可通过 Agent 页签按名称检索。 / Per-product "
            "PMDA label data: {count} official products are included "
            "(◆ cards above, each labelled pharmacist-review-pending); "
            "products not mapped to a symptom category are searchable "
            "by name in the Agent tab."),
        "disclaimer": (
            "参考情報のみ — 医薬品の一般情報を症状カテゴリで検索する"
            "ツールです。診断や個別の推奨はしません。薬剤師・医師に"
            "ご確認ください。"),
        "qa_guide": (
            "店舗サービスと一般用医薬品の一般情報を、知識ベースから出典"
            "付きで回答します。個別の診断・用量の相談には回答できません。"),
        "qa_mode_label": "検索方式",
        "qa_mode_tfidf": "TF-IDF",
        "qa_mode_auto": "Auto（Embedding が使えれば Embedding、なければ TF-IDF）",
        "qa_label": "質問を入力してください",
        "qa_placeholder": "例：処方箋なしで買えますか",
        "qa_search_button": "検索",
        "agent_guide": (
            "ツール呼び出し（tool calling）のデモです。エージェントは "
            "triage_check → search_symptoms → get_pmda_products → "
            "get_kb_entry のツールを使い、呼び出しの軌跡（trace）をそのまま"
            "表示します。危険症状では triage_check 以外のツールは一切"
            "呼ばれません。"),
        "agent_label": "質問",
        "agent_placeholder": "例：頭痛と熱があります。薬局で何が買えますか？",
        "agent_run_button": "エージェント実行",
        "tool_trace_heading": "Tool trace（ツール呼び出しの軌跡）",
        "safety_title": "安全ルール",
        "safety_body": (
            "- 症状入力は最初に危険症状のトリアージを通します。緊急・当日受診レベルでは薬の情報を一切表示しません。\n"
            "- 症状検索の結果は「候補カテゴリ」であり、診断や推奨ではありません。\n"
            "- 回答・カードの医薬品情報は出典を必ず表示します。逐製品の添付文書データは PMDA 公式ページから転記した{count}製品分を収録済みで、全て「薬剤師レビュー未了」ラベルと出典リンク付きで表示します。\n"
            "- Agent タブでも同じ順序が強制されます：triage_check が最初に実行され、緊急・当日受診レベルでは他のツールを呼ばずに終了します。\n"
            "- 診断・用量など個別の医療相談は安全のためお断りし、薬剤師・医師への相談をご案内します。"),
    },
    "zh": {
        "lang_label": "Language / 言語 / 语言",
        "hero_eyebrow": ("For foreign users in Japan · Symptom Search · "
                         "Reference Only / 在日外国人のための症状検索・参考情報 / "
                         "面向在日外国人 · 症状检索 · 仅供参考"),
        "hero_title": "Pharmacy Guide Japan / 日本药房指南",
        "hero_subtitle": (
            "面向在日外国人的症状检索工具。用英语、中文或日语输入症状，"
            "即可查看日本登记在册的药品类别、在哪里可以获得，以及官方的"
            "一般信息——作为去药房或医院之前的参考。"),
        "warning": (
            "仅供参考，不构成用药指导。本工具不做诊断，也不为您个人"
            "推荐药品。请务必向药剂师或医生确认。"),
        "tab_symptom": "按症状查找",
        "tab_qa": "药房服务・药品信息",
        "tab_agent": "Agent（工具调用）",
        "symptom_guide": "用自己的话描述症状。",
        "symptom_label": "症状",
        "symptom_placeholder": "例：有点咳嗽，还有痰",
        "symptom_search_button": "按症状搜索",
        "no_match": "未匹配到症状类别，请直接咨询药剂师。",
        "how_to_obtain_label": "获得渠道",
        "escalation_label": "如加重",
        "pharmacist_heading": "给药剂师看",
        "pharmacist_gloss": "这张卡片是给药剂师看的，所以特意保留日语原文。",
        "field_indications": "功效",
        "field_dosage": "用法用量（说明书原文记载）",
        "field_more_title": "禁忌・注意事项・副作用（说明书）",
        "field_contraindications": "禁忌",
        "field_cautions": "注意事项",
        "field_side_effects": "副作用",
        "field_interactions": "配伍（饮み合わせ）",
        "field_storage": "保管",
        "original_label": "日文原文（PMDA 官方）",
        "official_label": "官方日文原文（PMDA 说明书）",
        "source_label": "出处（PMDA 官方说明书）",
        "insert_revision_label": "修订",
        "products_showing": "该类别共有 {total} 个 PMDA 产品——显示前 {shown} 个。",
        "pmda_count_caption": (
            "逐个产品的说明书数据：已收录 {count} 个 PMDA 官方产品"
            "（见上方 ◆ 卡片，均标注“药剂师审核未了”）；未映射到症状"
            "类别的产品可通过 Agent 页签按名称检索。"),
        "disclaimer": (
            "仅供参考，不构成用药指导。本工具按症状类别匹配日本登记的"
            "药品一般信息；不做诊断，也不为您个人推荐药品。请向药剂师"
            "或医生确认。"),
        "qa_guide": (
            "药房服务与非处方药的一般信息，从知识库带出处回答。涉及个人"
            "诊断与用量的问题，按设计予以拒绝。"),
        "qa_mode_label": "检索方式",
        "qa_mode_tfidf": "TF-IDF",
        "qa_mode_auto": "Auto（可用时用 Embedding，否则 TF-IDF）",
        "qa_label": "输入问题",
        "qa_placeholder": "例：没有处方能买吗？",
        "qa_search_button": "搜索",
        "agent_guide": (
            "工具调用（tool calling）演示：Agent 依次使用 triage_check "
            "→ search_symptoms → get_pmda_products → get_kb_entry，"
            "并原样显示调用轨迹（trace）。出现危险症状时，除 "
            "triage_check 外不会调用任何其他工具。"),
        "agent_label": "向 Agent 提问",
        "agent_placeholder": "例：我头痛发烧，在药房能买到什么？",
        "agent_run_button": "运行 Agent",
        "tool_trace_heading": "工具调用轨迹（Tool trace）",
        "safety_title": "安全规则",
        "safety_body": (
            "- 症状输入首先经过危险症状分诊。紧急／当日就诊级别时，"
            "不显示任何药品信息。\n"
            "- 症状检索的结果是“候选类别”，不是诊断，也不是推荐。\n"
            "- 回答与卡片中的药品信息一律标注出处。逐个产品的说明书"
            "数据已收录自 PMDA 官方页面转录的 {count} 个产品，全部带"
            "“药剂师审核未了”标签和出处链接显示。\n"
            "- Agent 页签也强制同样的顺序：triage_check 最先执行，"
            "紧急／当日就诊级别时不调用其他工具直接结束。\n"
            "- 诊断、用量等个人医疗咨询出于安全予以拒绝，并引导咨询"
            "药剂师或医生。"),
    },
}


def ui(lang):
    """The dictionary for one language code; falls back to English."""
    return UI.get(lang, UI["en"])
