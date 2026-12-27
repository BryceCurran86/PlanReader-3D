"""Every click on the side menu opens its page, not every second one."""
import re
from pathlib import Path

from streamlit.testing.v1 import AppTest

SOURCE = Path(__file__).resolve().parents[1].joinpath("pb_planreader_3d_app.py").read_text(encoding="utf-8")
PART = re.search(r"    menu_options = \[.*?_pb_current_menu\"\] = menu\n", SOURCE, re.S).group(0)
APP = ("import streamlit as st\nworkspace={'id':1}\nclear_workspace_session_state_if_changed=lambda i: None\ndef go():\n" + PART
       + "    st.write('PAGE ' + menu)\n    if st.button('To the plan'):\n        st.session_state['_pb_nav_target']='drawing'\n"
         "        st.session_state['_pb_nav_payload']={'workspace_id':1}\n        st.rerun()\ngo()\n")


def test_each_click_opens_its_page_and_a_button_can_open_one_too():
    app = AppTest.from_string(APP).run()
    for page in ("Drawing Register", "Review & QA", "Plan Mapper", "Dashboard"):
        app.sidebar.radio[0].set_value(page).run()
        assert not app.exception and app.markdown[0].value == f"PAGE {page}"
    app.button[0].click().run()
    assert app.markdown[0].value == "PAGE Plan Mapper"
    app.sidebar.radio[0].set_value("Settings").run()
    assert app.markdown[0].value == "PAGE Settings"
