"""Streamlit UI for Pharmacy Guide Japan — V5 + trilingual UI (2026-12-10).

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

Trilingual UI (2026-12-10): a language selector at the top of the page
switches ALL chrome strings (i18n_ui.py — human-written JP/EN/ZH).
When English or Chinese is selected, the official Japanese insert
fields on the displayed product cards are machine translated
(translate.py), shown FIRST, with the Japanese original attached below
and the exact machine-translation notice on every translated card:
the translation is for reference only, the Japanese PMDA original is
authoritative. If translation is unavailable, the Japanese original is
shown with an "translation unavailable" notice. Japanese mode shows
the official original only. The pharmacist card is ALWAYS Japanese
(it is shown to a Japanese pharmacist) with a one-line gloss in the
selected language. Triage messages were already trilingual
(triage.py) and are unchanged.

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
    from i18n_ui import MT_NOTICE, MT_UNAVAILABLE, ui as ui_strings
    from products import load_products
    from rag import answer
    from symptom import symptom_search
    from translate import translate_text

    PMDA_PRODUCT_COUNT = len(load_products())

    from ui_theme import apply_theme, hero

    st.set_page_config(page_title="Pharmacy Guide Japan / 薬局ガイド",
                       page_icon="◎", layout="centered")
    apply_theme()

    # ------------------------------------------------------------------
    # Language selector — top of the page. The choice is kept in
    # session state; every string below comes from i18n_ui.UI[lang].
    LANG_CHOICES = [("en", "English"), ("jp", "日本語"), ("zh", "中文")]
    _labels = [label for _code, label in LANG_CHOICES]
    if "ui_lang_choice" not in st.session_state:
        st.session_state["ui_lang_choice"] = "English"
    _choice = st.radio("Language / 言語 / 语言", _labels, horizontal=True,
                       key="ui_lang_choice")
    lang = dict((label, code) for code, label in LANG_CHOICES)[_choice]
    st.session_state["ui_lang"] = lang
    t = ui_strings(lang)

    def tr_field(text):
        """Render-ready version of one official Japanese text field.

        Returns (display_text, status) where status is "original"
        (Japanese mode, or empty text), "translated" (machine
        translation succeeded) or "failed" (translation unavailable —
        the Japanese original is returned, never an invented text).
        """
        if lang == "jp" or not text:
            return text, "original"
        translated = translate_text(text, lang)
        if translated is None:
            return text, "failed"
        return translated, "translated"

    def mt_notices(statuses):
        """The mandatory notices for a block of tr_field() results:
        the machine-translation notice when anything was translated,
        and/or the unavailable notice when anything fell back."""
        if "translated" in statuses:
            st.caption(MT_NOTICE[lang])
        if "failed" in statuses:
            st.caption(MT_UNAVAILABLE)

    hero(t["hero_eyebrow"], t["hero_title"], t["hero_subtitle"])
    st.warning(t["warning"])

    tab_symptom, tab_qa, tab_agent = st.tabs([
        t["tab_symptom"], t["tab_qa"], t["tab_agent"],
    ])

    # ------------------------------------------------------------------
    with tab_symptom:
        st.write(t["symptom_guide"])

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
            t["symptom_label"],
            key="symptom_input",
            placeholder=t["symptom_placeholder"])
        if st.button(t["symptom_search_button"], type="primary") and sq:
            result = symptom_search(sq)
            tri = result["triage"]
            if tri["level"] in ("EMERGENCY", "URGENT"):
                # Red-flag triage: error banner only, no drug results.
                st.error(tri["text"])
            else:
                if tri["level"] == "CAUTION":
                    st.warning(tri["text"])
                if not result["matched"]:
                    st.info(t["no_match"])
                for m in result["matched"]:
                    st.markdown('<div class="yh-card">', unsafe_allow_html=True)
                    st.markdown(
                        f"### {m['name']['jp']} / {m['name']['en']} / {m['name']['zh']}")
                    st.markdown(
                        f"**{t['how_to_obtain_label']}:** "
                        f"{m['how_to_obtain']['label'][lang]}")
                    st.caption(
                        f"{t['escalation_label']}: "
                        f"{m['how_to_obtain']['escalation'][lang]}")
                    entry_statuses = set()
                    for e in m["entries"]:
                        st.markdown(f"**[{e['id']}] {e['title']}**")
                        content, status = tr_field(e["content"])
                        entry_statuses.add(status)
                        st.write(content)
                    mt_notices(entry_statuses)
                    for p in m.get("products", []):
                        st.markdown(
                            f"#### ◆ {p['name_jp']} / {p['name_en']} "
                            f"（{p['risk_class']}・{p['maker']}）")
                        if p["review_pending"]:
                            st.warning(p["review_label"])
                        statuses = set()
                        indications, s = tr_field(p["indications"])
                        statuses.add(s)
                        st.markdown(f"**{t['field_indications']}:** {indications}")
                        dosage, s = tr_field(p["label_dosage_text"])
                        statuses.add(s)
                        st.markdown(f"**{t['field_dosage']}:** {dosage}")
                        with st.expander(t["field_more_title"]):
                            for key, label_key in (
                                    ("contraindications", "field_contraindications"),
                                    ("cautions", "field_cautions"),
                                    ("side_effects", "field_side_effects"),
                                    ("interactions", "field_interactions"),
                                    ("storage", "field_storage")):
                                if key == "interactions" and not p["interactions"]:
                                    continue
                                value, s = tr_field(p[key])
                                statuses.add(s)
                                st.markdown(f"**{t[label_key]}:** {value}")
                        if lang == "jp":
                            st.caption(t["official_label"])
                        else:
                            with st.expander(t["original_label"]):
                                st.markdown(f"**{ui_strings('jp')['field_indications']}:** {p['indications']}")
                                st.markdown(f"**{ui_strings('jp')['field_dosage']}:** {p['label_dosage_text']}")
                                st.markdown(f"**{ui_strings('jp')['field_contraindications']}:** {p['contraindications']}")
                                st.markdown(f"**{ui_strings('jp')['field_cautions']}:** {p['cautions']}")
                                st.markdown(f"**{ui_strings('jp')['field_side_effects']}:** {p['side_effects']}")
                                if p["interactions"]:
                                    st.markdown(f"**{ui_strings('jp')['field_interactions']}:** {p['interactions']}")
                                st.markdown(f"**{ui_strings('jp')['field_storage']}:** {p['storage']}")
                            mt_notices(statuses)
                        st.caption(
                            f"{t['source_label']}: "
                            f"{p['pmda_source_url']} ・ "
                            f"{t['insert_revision_label']}: "
                            f"{p['insert_date_display']}")
                    if m.get("products_total", 0) > len(m.get("products", [])):
                        st.caption(t["products_showing"].format(
                            total=m["products_total"],
                            shown=len(m["products"])))
                    st.markdown(f"**{t['pharmacist_heading']}:**")
                    st.caption(t["pharmacist_gloss"])
                    st.markdown(
                        f"<div style='font-size:1.7rem;line-height:1.5'>"
                        f"{m['pharmacist_card_jp']}</div>",
                        unsafe_allow_html=True)
                    st.markdown("</div>", unsafe_allow_html=True)
                st.caption(t["disclaimer"])
                st.caption(t["pmda_count_caption"].format(
                    count=PMDA_PRODUCT_COUNT))

    # ------------------------------------------------------------------
    with tab_qa:
        st.write(t["qa_guide"])
        # Retrieval is fixed to TF-IDF for end users: it is the
        # measured-safe default (the low-confidence gate only works on
        # TF-IDF scores; embedding regressed out-of-scope interception
        # in the 2026-12-05 evaluation). The mode toggle and the
        # backend caption were removed from the UI as developer jargon
        # (user fix 2026-12-10); rag.answer() keeps the mode parameter
        # and the API still reports the backend — only the user-facing
        # controls are gone.
        q = st.text_input(t["qa_label"], placeholder=t["qa_placeholder"])
        if st.button(t["qa_search_button"], type="primary") and q:
            result = answer(q, mode="tfidf")
            tri = result.get("triage") or {}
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
        st.write(t["agent_guide"])
        aq = st.text_input(
            t["agent_label"],
            key="agent_input",
            placeholder=t["agent_placeholder"])
        if st.button(t["agent_run_button"], type="primary") and aq:
            ar = run_agent(aq)
            st.caption(f"planner: {ar['planner']} — {ar['planner_note']}")
            st.markdown(f"**{t['tool_trace_heading']}**")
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

    with st.expander(t["safety_title"]):
        st.write(t["safety_body"].format(count=PMDA_PRODUCT_COUNT))
