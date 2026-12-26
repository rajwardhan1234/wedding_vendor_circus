"""Streamlit chat UI for the wedding-management assistant."""

from __future__ import annotations

import uuid
import streamlit as st

from src.db import get_conn
from src.eye import Eye
from src.memory import Memory
from src.pipeline import handle_message

st.set_page_config(page_title="Wedding Planning Assistant", page_icon="💍", layout="wide")
st.title("💍 Family Wedding Planning Assistant")


def _get_or_init_wedding():
    with get_conn() as conn:
        with conn.cursor() as cur:
            cur.execute("SELECT id::text, name, wedding_date, venue, city FROM wedding ORDER BY created_at LIMIT 1")
            wedding = cur.fetchone()
            if not wedding:
                return None, []
            cur.execute(
                "SELECT id::text, name, role, can_approve FROM members WHERE wedding_id = %s ORDER BY name",
                (wedding["id"],),
            )
            members = [dict(r) for r in cur.fetchall()]
            return dict(wedding), members


wedding, members = _get_or_init_wedding()

if not wedding:
    st.info("No wedding registered in Neon yet. Create your wedding and first approver below.")
    with st.form("init_wedding"):
        w_name = st.text_input("Wedding Name", value="Family Wedding")
        admin_name = st.text_input("Admin / Approver Name", value="Rajeev")
        member_name = st.text_input("Second Member Name (non-approver, optional)", value="Anju")
        submitted = st.form_submit_button("Initialize Wedding")
        if submitted and w_name.strip() and admin_name.strip():
            with get_conn() as conn:
                with conn.cursor() as cur:
                    cur.execute(
                        "INSERT INTO wedding (name) VALUES (%s) RETURNING id::text",
                        (w_name.strip(),),
                    )
                    wid = cur.fetchone()["id"]
                    cur.execute(
                        "INSERT INTO members (wedding_id, name, role, can_approve) VALUES (%s, %s, 'admin', true)",
                        (wid, admin_name.strip()),
                    )
                    if member_name.strip():
                        cur.execute(
                            "INSERT INTO members (wedding_id, name, role, can_approve) VALUES (%s, %s, 'member', false)",
                            (wid, member_name.strip()),
                        )
            st.rerun()
    st.stop()

if "chat_id" not in st.session_state:
    st.session_state.chat_id = str(uuid.uuid4())

with st.sidebar:
    st.subheader(wedding["name"])
    st.caption(
        f"Date: {wedding.get('wedding_date') or 'TBD'} | "
        f"Venue: {wedding.get('venue') or 'TBD'} | "
        f"City: {wedding.get('city') or 'TBD'}"
    )

    if not members:
        st.warning("No members found. Add a member below.")
        st.stop()

    member_labels = {
        f"{m['name']} ({m['role']}{' · approver' if m['can_approve'] else ''})": m["id"]
        for m in members
    }
    selected_label = st.selectbox("Chatting as", list(member_labels.keys()))
    member_id = member_labels[selected_label]

    if st.button("New Chat Thread"):
        st.session_state.chat_id = str(uuid.uuid4())
        st.rerun()

    with st.expander("Add Family Member"):
        with st.form("add_member", clear_on_submit=True):
            new_name = st.text_input("Name")
            new_role = st.selectbox("Role", ["member", "admin", "viewer"])
            new_approve = st.checkbox("Can approve changes", value=False)
            if st.form_submit_button("Add") and new_name.strip():
                with get_conn() as conn:
                    with conn.cursor() as cur:
                        cur.execute(
                            "INSERT INTO members (wedding_id, name, role, can_approve) VALUES (%s, %s, %s, %s)",
                            (wedding["id"], new_name.strip(), new_role, new_approve),
                        )
                st.rerun()

    with st.expander("Live DB Snapshot (Eye)"):
        with get_conn() as conn:
            eye = Eye(conn)
            sched = eye.run_query(wedding["id"], "event_schedule")["rows"]
            bal = eye.run_query(wedding["id"], "vendor_balance")["rows"]
            pending = Memory(conn).get_active_pending(st.session_state.chat_id)
        st.write("**Pending:**", pending or "None")
        st.write("**Events:**", len(sched))
        if sched:
            st.dataframe(sched, use_container_width=True, hide_index=True)
        st.write("**Vendor Balances:**", len(bal))
        if bal:
            st.dataframe(bal, use_container_width=True, hide_index=True)

# Load persisted chat history from Neon
with get_conn() as conn:
    turns = Memory(conn).get_recent_turns(st.session_state.chat_id, limit=50)

for turn in turns:
    role = "assistant" if turn["role"] == "bot" else "user"
    with st.chat_message(role):
        st.markdown(turn["text"])

if prompt := st.chat_input("Message the wedding assistant..."):
    with st.chat_message("user"):
        st.markdown(prompt)
    with st.spinner("Thinking..."):
        with get_conn() as conn:
            reply = handle_message(conn, st.session_state.chat_id, member_id, prompt)
    with st.chat_message("assistant"):
        st.markdown(reply)
    st.rerun()
