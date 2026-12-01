"""Minimal Streamlit UI for the Pharmacy AI Assistant (RAG MVP).

Run locally:  streamlit run app.py
Deploy:       Streamlit Community Cloud, main file = app.py (see README).

The retrieval/safety logic lives in rag.py (pure standard library).
Streamlit is only the UI layer, so imports are guarded: if streamlit is
not installed, running this file directly prints how to install/run it
instead of crashing with a traceback.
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
        print("Or use the CLI instead: python3 rag.py \"処方箋なしで買えますか\"")
else:
    from rag import answer

    st.set_page_config(page_title="薬局AIアシスタント / Pharmacy AI Assistant")
    st.title("💊 薬局AIアシスタント")
    st.caption(
        "店舗サービスと一般用医薬品の一般情報を、知識ベースから出典付きで回答します。"
        "個別の診断・用量の相談には回答できません。"
    )

    q = st.text_input("質問を入力してください / Ask a question",
                      placeholder="例：処方箋なしで買えますか")
    if st.button("検索 / Search") and q:
        result = answer(q)
        if result["refused"]:
            st.warning(result["text"])
        else:
            st.write(result["text"])

    with st.expander("使い方・安全ルール / Safety rules"):
        st.write(
            "- 回答は知識ベース（36件）の出典を必ず表示します。\n"
            "- 診断・用量など個別の医療相談は安全のためお断りし、薬剤師・医師への相談をご案内します。\n"
            "- 医薬品に関する回答には一般情報である旨と相談勧奨を併記します。"
        )
