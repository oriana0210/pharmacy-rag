"""Streamlit UI for Pharmacy Guide Japan — V5.

Product (docs/product-document.md): a fuzzy symptom-search tool for
FOREIGN users in Japan. Primary flow: symptom input in the user's own
language (EN/ZH/JP) -> red-flag triage -> symptom-category cards with
general information from the knowledge base, how-to-obtain channel
labels, a large Japanese communication card for the pharmacist, and —
since V5 — the real PMDA products for the category, transcribed from
the official PMDA package inserts and always shown with the
"pharmacist review pending" label and the PMDA source link.
The original pharmacy Q&A (rag.answer) is the second tab; the third
tab is the tool-calling agent (agent.py), whose visible tool trace is
the demo artefact of that layer.

Run locally:  streamlit run app.py
Deploy:       Streamlit Community Cloud, main file = app.py (see README).

All logic lives in symptom.py / rag.py / triage.py (pure standard
library). Streamlit is only the UI layer, so imports are guarded: if
streamlit is not installed, running this file directly prints how to
install/run it instead of crashing with a traceback.
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

try:
    import streamlit as st
except ImportError:  # pragma: no cover
    st = None

if st is None:
    if __name__ == "__main__":
        print("streamlit is not installed. Install with: pip install streamlit")
        print("Or use the CLI instead: python3 symptom.py \"I have a headache and a fever\"")
        print("Or the Q&A CLI: python3 rag.py \"処方箋なしで買えますか\"")
else:
    from agent import run_agent
    from products import load_products
    from rag import answer
    from symptom import DISCLAIMER, symptom_search

    PMDA_PRODUCT_COUNT = len(load_products())

    from ui_theme import apply_theme, hero

    st.set_page_config(page_title="Pharmacy Guide Japan / 薬局ガイド",
                       page_icon="◎", layout="centered")
    apply_theme()
    hero("For foreign users in Japan \u00b7 Symptom Search \u00b7 Reference Only",
         "Pharmacy Guide Japan",
         "在日外国人のための症状検索ツール / A symptom search tool for foreign "
         "users in Japan. Type your symptoms in English, Chinese or Japanese "
         "and see which categories of medicine are registered in Japan, where "
         "they are obtained, and the official general information — as a "
         "reference to prepare your visit to a pharmacy or hospital.")

    st.warning(
        "Reference only — not medical guidance. This tool does not diagnose "
        "and does not recommend medicine for you. Always confirm with a "
        "pharmacist or doctor. / 参考情報のみ：本ツールは診断や個別の推奨は"
        "しません。必ず薬剤師・医師にご確認ください。")

    tab_symptom, tab_qa, tab_agent = st.tabs([
        "症状から探す / Symptom search",
        "薬局サービス・薬の情報 / Pharmacy Q&A",
        "Agent (tool calling)",
    ])

    # ------------------------------------------------------------------
    with tab_symptom:
        st.write("症状を自分の言葉で入力してください / Describe your "
                 "symptoms in your own words / 用自己的话描述症状")

        examples = [
            ("EN: headache + fever", "I have a headache and a fever"),
            ("EN: hay fever", "My hay fever is terrible, I can't stop sneezing"),
            ("中文：有点咳嗽", "有点咳嗽，还有痰"),
            ("中文：胃痛烧心", "我胃痛，还烧心反酸"),
            ("日本語：頭痛と熱", "頭が痛くて熱があります"),
            ("日本語：目がかゆい", "目がかゆくて充血しています"),
        ]
        cols = st.columns(3)
        for i, (label, text) in enumerate(examples):
            if cols[i % 3].button(label, key=f"ex{i}"):
                st.session_state["symptom_input"] = text

        sq = st.text_input(
            "症状 / Symptoms / 症状",
            key="symptom_input",
            placeholder="例：I have a headache and a fever / 有点咳嗽 / 咳と痰が出ます")
        if st.button("症状で検索 / Search by symptom", type="primary") and sq:
            result = symptom_search(sq)
            tri = result["triage"]
            if tri["level"] in ("EMERGENCY", "URGENT"):
                # Red-flag triage: error banner only, no drug results.
                st.error(tri["text"])
            else:
                if tri["level"] == "CAUTION":
                    st.warning(tri["text"])
                if not result["matched"]:
                    st.info("該当する症状カテゴリが見つかりませんでした。"
                            "薬剤師へ直接ご相談ください。 / No matching "
                            "category found — please consult a pharmacist "
                            "directly. / 未匹配到类别，请直接咨询药剂师。")
                for m in result["matched"]:
                    st.markdown('<div class="yh-card">', unsafe_allow_html=True)
                    st.markdown(
                        f"### {m['name']['jp']} / {m['name']['en']} / {m['name']['zh']}")
                    st.markdown(
                        f"**渠道 / How to obtain:** "
                        f"{m['how_to_obtain']['label']['en']} / "
                        f"{m['how_to_obtain']['label']['zh']} / "
                        f"{m['how_to_obtain']['label']['jp']}")
                    st.caption(
                        f"If it gets worse / 悪化したら / 如加重："
                        f"{m['how_to_obtain']['escalation']['en']} / "
                        f"{m['how_to_obtain']['escalation']['jp']} / "
                        f"{m['how_to_obtain']['escalation']['zh']}")
                    for e in m["entries"]:
                        st.markdown(f"**[{e['id']}] {e['title']}**")
                        st.write(e["content"])
                    for p in m.get("products", []):
                        st.markdown(
                            f"#### ◆ {p['name_jp']} / {p['name_en']} "
                            f"（{p['risk_class']}・{p['maker']}）")
                        if p["review_pending"]:
                            st.warning(p["review_label"])
                        st.markdown(f"**効能・効果 / Indications:** {p['indications']}")
                        st.markdown(f"**用法・用量（添付文書の記載）/ Label dosage:** {p['label_dosage_text']}")
                        with st.expander("禁忌・注意・副作用（添付文書）/ Contraindications, cautions, side effects"):
                            st.markdown(f"**してはいけないこと / Contraindications:** {p['contraindications']}")
                            st.markdown(f"**使用上の注意 / Cautions:** {p['cautions']}")
                            st.markdown(f"**副作用 / Side effects:** {p['side_effects']}")
                            if p["interactions"]:
                                st.markdown(f"**飲み合わせ / Interactions:** {p['interactions']}")
                            st.markdown(f"**保管 / Storage:** {p['storage']}")
                        st.caption(
                            f"出典 / Source (PMDA official package insert): "
                            f"{p['pmda_source_url']} ・ 改訂 / Insert revision: "
                            f"{p['insert_date_display']}")
                    if m.get("products_total", 0) > len(m.get("products", [])):
                        st.caption(
                            f"このカテゴリの PMDA 製品は全 "
                            f"{m['products_total']} 件 — 上位 "
                            f"{len(m['products'])} 件を表示しています。 / "
                            f"{m['products_total']} PMDA products in this "
                            f"category — showing the first "
                            f"{len(m['products'])}.")
                    st.markdown("**薬剤師に見せる一言 / Show this to the pharmacist / 给药剂师看：**")
                    st.markdown(
                        f"<div style='font-size:1.7rem;line-height:1.5'>"
                        f"{m['pharmacist_card_jp']}</div>",
                        unsafe_allow_html=True)
                    st.markdown("</div>", unsafe_allow_html=True)
                st.caption(DISCLAIMER)
                st.caption(f"逐个产品的说明书数据：已收录 {PMDA_PRODUCT_COUNT} "
                           "个 PMDA 官方产品（见上方 ◆ 卡片，均标注“药剂师"
                           "审核未了”）；未映射到症状类别的产品可通过 Agent "
                           "页签按名称检索。 / Per-product PMDA label data: "
                           f"{PMDA_PRODUCT_COUNT} official products are "
                           "included (◆ cards above, each labelled "
                           "pharmacist-review-pending); products not mapped "
                           "to a symptom category are searchable by name "
                           "in the Agent tab.")

    # ------------------------------------------------------------------
    with tab_qa:
        st.write("店舗サービスと一般用医薬品の一般情報を、知識ベースから出典付きで"
                 "回答します。個別の診断・用量の相談には回答できません。 / "
                 "Pharmacy-service and general drug-information questions, "
                 "answered with citations. Personal diagnosis and dosage "
                 "questions are refused by design.")
        mode_label = st.selectbox(
            "検索方式 / Retrieval mode",
            ["TF-IDF", "Auto (Embedding if available, else TF-IDF)"],
            index=0)
        mode = "auto" if mode_label.startswith("Auto") else "tfidf"

        q = st.text_input("質問を入力してください / Ask a question",
                          placeholder="例：処方箋なしで買えますか")
        if st.button("検索 / Search", type="primary") and q:
            result = answer(q, mode=mode)
            tri = result.get("triage") or {}
            if result.get("backend"):
                st.caption(f"backend: {result['backend']}")
            if tri.get("level") in ("EMERGENCY", "URGENT"):
                st.error(result["text"])
            elif result["refused"]:
                st.warning(result["text"])
            else:
                if tri.get("level") == "CAUTION":
                    st.warning(tri["text"])
                st.markdown('<div class="yh-card">', unsafe_allow_html=True)
                st.write(result["text"])
                st.markdown("</div>", unsafe_allow_html=True)

    # ------------------------------------------------------------------
    with tab_agent:
        st.write("ツール呼び出し（tool calling）のデモです。エージェントは "
                 "triage_check → search_symptoms → get_pmda_products → "
                 "get_kb_entry のツールを使い、呼び出しの軌跡（trace）を"
                 "そのまま表示します。危険症状では triage_check 以外の"
                 "ツールは一切呼ばれません。 / Tool-calling demo: the "
                 "agent works through visible tools and shows its trace. "
                 "Red-flag symptoms stop the run after triage_check — no "
                 "other tool is called.")
        aq = st.text_input(
            "質問 / Ask the agent",
            key="agent_input",
            placeholder="例：I have a headache and a fever, what can I get at a pharmacy?")
        if st.button("エージェント実行 / Run agent", type="primary") and aq:
            ar = run_agent(aq)
            st.caption(f"planner: {ar['planner']} — {ar['planner_note']}")
            st.markdown("**Tool trace**")
            for i, s in enumerate(ar["trace"], 1):
                st.markdown(
                    f"{i}. `{s['tool']}` {s['arguments']} → {s['result_summary']}")
            tri_a = ar.get("triage") or {}
            if tri_a.get("level") in ("EMERGENCY", "URGENT"):
                st.error(ar["answer"])
            elif ar["refused"]:
                st.warning(ar["answer"])
            else:
                if tri_a.get("level") == "CAUTION":
                    st.warning(tri_a["text"])
                st.markdown('<div class="yh-card">', unsafe_allow_html=True)
                st.write(ar["answer"])
                st.markdown("</div>", unsafe_allow_html=True)

    with st.expander("安全ルール / Safety rules"):
        st.write(
            "- 症状入力は最初に危険症状のトリアージを通します。緊急・当日受診レベルでは薬の情報を一切表示しません。\n"
            "- 症状検索の結果は「候補カテゴリ」であり、診断や推奨ではありません。\n"
            f"- 回答・カードの医薬品情報は出典を必ず表示します。逐製品の添付文書データは PMDA 公式ページから転記した{PMDA_PRODUCT_COUNT}製品分を収録済みで、全て「薬剤師レビュー未了」ラベルと出典リンク付きで表示します。\n"
            "- Agent タブでも同じ順序が強制されます：triage_check が最初に実行され、緊急・当日受診レベルでは他のツールを呼ばずに終了します。\n"
            "- 診断・用量など個別の医療相談は安全のためお断りし、薬剤師・医師への相談をご案内します。"
        )
