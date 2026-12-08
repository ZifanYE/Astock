# -*- coding: utf-8 -*-
"""
journal.py —— 研究日志（量化交易页里的一个 tab）
================================================
数据来源：data/journal.json，每有新发现、踩坑或策略结论就追加一条（新的放最前）。本页只读展示。
"""
import os
import json

import streamlit as st

PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "journal.json")
TAG_ICON = {"发现": "💡", "因子": "🔬", "策略": "🧪", "数据": "🗄️", "修复": "🔧", "计划": "🗺️"}


def _load():
    if not os.path.exists(PATH):
        return None
    with open(PATH, encoding="utf-8") as f:
        return json.load(f)


def _tags(e):
    return " ".join(f"{TAG_ICON.get(t, '🏷️')} {t}" for t in e.get("tags", []))


def render_journal_ui():
    data = _load()
    if not data or not data.get("entries"):
        st.info("还没有研究日志。")
        return

    entries = sorted(data["entries"], key=lambda e: e["date"], reverse=True)
    st.caption(data.get("about", ""))

    all_tags = sorted({t for e in entries for t in e.get("tags", [])},
                      key=lambda t: list(TAG_ICON).index(t) if t in TAG_ICON else 99)
    picked = st.multiselect("按标签筛选", all_tags, default=[], placeholder="全部",
                            key="journal_tags")
    if picked:
        entries = [e for e in entries if set(picked) & set(e.get("tags", []))]

    for i, e in enumerate(entries):
        with st.expander(f"**{e['date']}**　{e['title']}", expanded=(i == 0)):
            st.caption(_tags(e))
            if e.get("summary"):
                st.markdown(f"> {e['summary']}")
            metrics = e.get("metrics") or []
            for k in range(0, len(metrics), 4):
                row = metrics[k:k + 4]
                for c, m in zip(st.columns(len(row)), row):
                    c.metric(m["label"], m["value"])
                    if m.get("note"):
                        c.caption(m["note"])
            if e.get("body"):
                st.markdown(e["body"])
