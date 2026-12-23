"""브라우저 LocalStorage와 st.session_state를 잇는 작은 컴포넌트."""
import json

import streamlit as st

import coach

_JS = """
const KEY = "fitness-coach-v1";
export default function ({ data, setStateValue }) {
  try {
    if (data.save !== null) localStorage.setItem(KEY, data.save);
    else setStateValue("loaded", localStorage.getItem(KEY) ?? "");
  } catch (e) {
    if (data.save === null) setStateValue("loaded", "");
  }
}
"""
_bridge = st.components.v2.component("local_storage", js=_JS)


def sync() -> dict:
    """처음에는 브라우저에서 읽고, 그 뒤에는 실행할 때마다 현재 상태를 브라우저에 쓴다.

    기록을 바꾼 코드는 st.rerun()을 불러야 바로 저장된다.
    """
    store = st.session_state.get("store")
    save = None if store is None else json.dumps(store, ensure_ascii=False)
    result = _bridge(key="local_storage", data={"save": save}, on_loaded_change=lambda: None)
    if store is None:
        if result.loaded is None:
            st.caption("저장된 기록을 불러오는 중…")
            st.stop()
        st.session_state.store = coach.parse_store(result.loaded)
        st.rerun()
    return store
