import io

from PIL import Image

from model_client import build_computer_use_messages, encode_image, parse_uitars_output
from model_client.uitars import add_box_token


def _img(w=1708, h=952):
    buf = io.BytesIO()
    Image.new("RGB", (w, h)).save(buf, format="PNG")
    return encode_image(buf.getvalue())


def test_click_with_box_tokens_and_thought():
    r = parse_uitars_output("Thought: 点击 Help 菜单。\nAction: click(start_box='<|box_start|>(252,12)<|box_end|>')")
    assert r.ok and r.thought == "点击 Help 菜单。"
    a = r.actions[0]
    assert (a.action_type, a.start, a.known) == ("click", (252.0, 12.0), True)


def test_plain_start_box_as_produced_by_llama_cpp():
    r = parse_uitars_output("Thought: x\nAction: click(start_box='(1470,13)')")
    assert r.actions[0].start == (1470.0, 13.0)


def test_point_tag_format_and_box_centre():
    r = parse_uitars_output("Action: left_double(point='<point>100 200</point>')")
    assert r.actions[0].action_type == "left_double" and r.actions[0].start == (100.0, 200.0)
    r = parse_uitars_output("Action: click(start_box='(10,20,30,60)')")
    assert r.actions[0].start == (20.0, 40.0) and r.actions[0].start_box == (10.0, 20.0, 30.0, 60.0)


def test_drag_scroll_hotkey_type_finished():
    r = parse_uitars_output("Action: drag(start_box='(1,2)', end_box='(3,4)')")
    assert (r.actions[0].start, r.actions[0].end) == ((1.0, 2.0), (3.0, 4.0))
    r = parse_uitars_output("Action: scroll(start_box='(5,6)', direction='down')")
    assert r.actions[0].args["direction"] == "down"
    r = parse_uitars_output("Action: hotkey(key='ctrl c')")
    assert r.actions[0].args == {"key": "ctrl c"} and r.actions[0].start is None
    r = parse_uitars_output("Action: type(content='你好\\n')")
    assert r.actions[0].args["content"] == "你好\n"
    r = parse_uitars_output("Action: type(content='it's done')")      # unescaped quote
    assert r.ok and r.actions[0].args["content"] == "it's done"
    r = parse_uitars_output("Thought: 完成\nAction: finished(content='已找到\\\"No Problems\\\"')")
    assert r.actions[0].action_type == "finished" and r.actions[0].args["content"] == '已找到"No Problems"'


def test_multiple_actions_and_unknown_action():
    r = parse_uitars_output("Action: click(start_box='(1,1)')\n\nhotkey(key='enter')")
    assert [a.action_type for a in r.actions] == ["click", "hotkey"]
    r = parse_uitars_output("Action: open_app(app_name='notepad')")
    assert r.actions[0].known is False and r.actions[0].args == {"app_name": "notepad"}


def test_missing_or_broken_action_is_reported():
    r = parse_uitars_output("Thought: I am thinking")
    assert not r.ok and r.errors and r.thought == "I am thinking"
    r = parse_uitars_output("Action: click(start_box='(1)')")
    assert r.errors


def test_add_box_token():
    assert add_box_token("Thought: t\nAction: click(start_box='(5,6)')") == \
        "Thought: t\nAction: click(start_box='<|box_start|>(5,6)<|box_end|>')"


def test_build_computer_use_messages_layout_and_history_limit():
    cur, h1, h2, h3 = _img(), _img(), _img(), _img()
    hist = [(h1, "Thought: a\nAction: click(start_box='(1,1)')"), (h2, "Thought: b\nAction: wait()"),
            (h3, "Thought: c\nAction: hotkey(key='enter')")]
    msgs = build_computer_use_messages("打开记事本", cur, history=hist, max_history_images=1)
    assert msgs[0] == {"role": "system", "content": "You are a helpful assistant."}
    assert "## User Instruction\n打开记事本" in msgs[1]["content"] and "Use Chinese" in msgs[1]["content"]
    roles = [m["role"] for m in msgs]
    assert roles == ["system", "user", "assistant", "assistant", "user", "assistant", "user"]
    assert "<|box_start|>(1,1)<|box_end|>" in msgs[2]["content"]
    n_images = sum(1 for m in msgs if isinstance(m["content"], list))
    assert n_images == 2 and msgs[-1]["content"][0]["image_url"]["url"] == cur.data_url
