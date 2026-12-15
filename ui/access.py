"""Authenticate before rendering any field data, including snapshot links."""
import streamlit as st

from utils.accounts import AccountConfigError, authenticate, configured_accounts


def _sign_out():
    st.session_state.clear()


def require_account():
    if "ws" in st.query_params:
        del st.query_params["ws"]
        st.warning("Workspace links are retired. Enter your key in My fields.")
    try:
        accounts = configured_accounts()
    except AccountConfigError:
        _sign_out()
        st.error("Sign-in is unavailable. Ask the operator to check the account file.")
        st.stop()

    session = st.session_state.get("_account")
    if session and (not accounts or accounts.get(session[0]) != session[1]):
        _sign_out()
        session = None
    if accounts is None:
        return None
    if session:
        st.sidebar.caption(f"Signed in as {session[0]}")
        st.sidebar.button("Sign out", on_click=_sign_out, key="sign_out")
        return session[0]

    st.title("AgriSense")
    with st.form("sign_in", clear_on_submit=True):
        token = st.text_input("Account access token", type="password")
        if st.form_submit_button("Sign in"):
            owner = authenticate(accounts, token.strip())
            if owner:
                _sign_out()
                st.session_state["_account"] = (owner, accounts[owner])
                st.rerun()
            st.error("Invalid access token.")
    st.stop()
