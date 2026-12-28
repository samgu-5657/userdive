"""UI-TARS-1.5 native prompt and response parser. Parsing only: nothing here executes actions.

Prompt and action space follow the official UI-TARS-1.5-7B usage in OSWorld
(mm_agents/uitars15_v1.py: UITARS_USR_PROMPT_THOUGHT + UITARS_NORMAL_ACTION_SPACE).
Coordinates in parsed actions are raw model values: absolute pixels of the image that was sent
(ImageInput.sent_size). Convert with screen.coordinate_mapper.pixels_to_screen(...) later.
"""
from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field
from typing import Sequence

from .images import ImageInput

SYSTEM_PROMPT = "You are a helpful assistant."

COMPUTER_USE_ACTION_SPACE = """
click(start_box='<|box_start|>(x1,y1)<|box_end|>')
left_double(start_box='<|box_start|>(x1,y1)<|box_end|>')
right_single(start_box='<|box_start|>(x1,y1)<|box_end|>')
drag(start_box='<|box_start|>(x1,y1)<|box_end|>', end_box='<|box_start|>(x3,y3)<|box_end|>')
hotkey(key='')
type(content='') #If you want to submit your input, use "\\n" at the end of `content`.
scroll(start_box='<|box_start|>(x1,y1)<|box_end|>', direction='down or up or right or left')
wait() #Sleep for 5s and take a screenshot to check for any changes.
finished(content='xxx') # Use escape characters \\', \\", and \\n in content part to ensure we can parse the content in normal python string format.
"""

COMPUTER_USE_PROMPT = """You are a GUI agent. You are given a task and your action history, with screenshots. You need to perform the next action to complete the task. 

## Output Format
```
Thought: ...
Action: ...
```

## Action Space
{action_space}

## Note
- Use {language} in `Thought` part.
- Write a small plan and finally summarize your next action (with its target element) in one sentence in `Thought` part.

## User Instruction
{instruction}
"""

KNOWN_ACTIONS = {"click", "left_single", "left_double", "right_single", "hover", "drag", "select", "hotkey",
                 "press", "keydown", "keyup", "type", "scroll", "wait", "finished", "call_user"}

_NUM = r"-?\d+(?:\.\d+)?"


@dataclass
class UITarsAction:
    action_type: str
    args: dict[str, str] = field(default_factory=dict)
    start: tuple[float, float] | None = None       # raw model-pixel point (box centre if a box)
    end: tuple[float, float] | None = None
    start_box: tuple[float, float, float, float] | None = None
    end_box: tuple[float, float, float, float] | None = None
    raw: str = ""
    known: bool = True


@dataclass
class UITarsResponse:
    raw: str
    thought: str | None = None
    reflection: str | None = None
    actions: list[UITarsAction] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return bool(self.actions) and not self.errors


def build_computer_use_messages(instruction: str, screenshot: ImageInput, *,
                                history: Sequence[tuple[ImageInput | None, str]] = (),
                                language: str = "Chinese", max_history_images: int = 2) -> list[dict]:
    """Official message layout: system, prompt text, then per past step [screenshot], assistant
    response, and finally the current screenshot. Only the last ``max_history_images`` past
    screenshots are included (older steps keep their text response only)."""
    msgs: list[dict] = [{"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": COMPUTER_USE_PROMPT.format(
                            action_space=COMPUTER_USE_ACTION_SPACE, language=language, instruction=instruction)}]
    hist = list(history)
    first_with_image = max(0, len(hist) - max_history_images)
    for i, (img, response) in enumerate(hist):
        if img is not None and i >= first_with_image:
            msgs.append({"role": "user", "content": [img.content_part()]})
        msgs.append({"role": "assistant", "content": add_box_token(response)})
    msgs.append({"role": "user", "content": [screenshot.content_part()]})
    return msgs


def add_box_token(text: str) -> str:
    """Re-insert <|box_start|>/<|box_end|> around (x,y) points of past responses (official helper)."""
    if "Action: " not in text or "start_box=" not in text:
        return text
    head, *actions = text.split("Action: ")
    out = []
    for a in actions:
        a = a.strip()
        for kind, x, y in re.findall(r"(start_box|end_box)='\((\d+),\s*(\d+)\)'", a):
            a = a.replace(f"{kind}='({x},{y})'", f"{kind}='<|box_start|>({x},{y})<|box_end|>'")
        out.append(a)
    return head + "Action: " + "\n\n".join(out)


def _normalize(action: str) -> str:
    s = action.strip().replace("<|box_start|>", "").replace("<|box_end|>", "")
    s = re.sub(rf"<point>\s*({_NUM})[\s,]+({_NUM})\s*</point>", r"(\1,\2)", s)
    s = re.sub(rf"<bbox>\s*({_NUM})[\s,]+({_NUM})[\s,]+({_NUM})[\s,]+({_NUM})\s*</bbox>", r"(\1,\2,\3,\4)", s)
    s = re.sub(r"\bstart_point\s*=", "start_box=", s)
    s = re.sub(r"\bend_point\s*=", "end_box=", s)
    s = re.sub(r"(?<![\w])point\s*=", "start_box=", s)
    return s


def _unescape(s: str) -> str:
    return s.replace("\\n", "\n").replace("\\'", "'").replace('\\"', '"').replace("\\\\", "\\")


def _parse_call(s: str) -> tuple[str, dict[str, str]]:
    try:
        node = ast.parse(s, mode="eval").body
    except SyntaxError:
        m = re.match(r"^\s*(type|finished)\(\s*content\s*=\s*(['\"])(.*)\2\s*\)\s*$", s, re.S)
        if m:  # unescaped quotes inside content
            return m.group(1), {"content": _unescape(m.group(3))}
        raise
    if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
        raise ValueError("not a function call")
    args: dict[str, str] = {}
    for kw in node.keywords:
        if kw.arg is None or not isinstance(kw.value, ast.Constant):
            raise ValueError(f"unsupported argument in {s!r}")
        args[kw.arg] = str(kw.value.value)
    for i, a in enumerate(node.args):
        if not isinstance(a, ast.Constant):
            raise ValueError(f"unsupported positional argument in {s!r}")
        args[f"_{i}"] = str(a.value)
    return node.func.id, args


def parse_uitars_output(text: str) -> UITarsResponse:
    res = UITarsResponse(raw=text)
    t = text.strip()
    m = re.search(r"Thought:\s*(.*?)(?=\n\s*Action:|\Z)", t, re.S)
    if m:
        res.thought = m.group(1).strip()
    m = re.search(r"Reflection:\s*(.*?)(?=\n\s*(?:Action_Summary|Thought|Action):|\Z)", t, re.S)
    if m:
        res.reflection = m.group(1).strip()
    if res.thought is None:
        m = re.search(r"Action_Summary:\s*(.*?)(?=\n\s*Action:|\Z)", t, re.S)
        if m:
            res.thought = m.group(1).strip()
    idx = t.rfind("Action:")
    if idx < 0:
        res.errors.append("no 'Action:' in model output")
        return res
    block = t[idx + len("Action:"):].strip()
    pieces = [p.strip() for p in re.split(r"\)\s*\n\s*\n+", block) if p.strip()]
    for k, p in enumerate(pieces):
        if k < len(pieces) - 1 or not p.endswith(")"):
            p = p if p.endswith(")") else p + ")"
        try:
            name, args = _parse_call(_normalize(p))
        except (SyntaxError, ValueError) as e:
            res.errors.append(f"cannot parse action {p!r}: {e}")
            continue
        act = UITarsAction(action_type=name, args=args, raw=p, known=name in KNOWN_ACTIONS)
        for key in ("start_box", "end_box"):
            if key not in args:
                continue
            nums = [float(n) for n in re.findall(_NUM, args[key])]
            if len(nums) == 2:
                pt, box = (nums[0], nums[1]), None
            elif len(nums) == 4:
                pt, box = ((nums[0] + nums[2]) / 2, (nums[1] + nums[3]) / 2), tuple(nums)
            else:
                res.errors.append(f"{name}: cannot read coordinates from {key}={args[key]!r}")
                continue
            if key == "start_box":
                act.start, act.start_box = pt, box
            else:
                act.end, act.end_box = pt, box
        res.actions.append(act)
    return res
