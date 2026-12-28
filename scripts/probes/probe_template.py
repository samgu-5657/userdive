"""Dump chat template info and compare raw-completion vs chat output. Writes probe_template.out.txt."""
import json
import httpx

c = httpx.Client(timeout=120)
out = []
p = c.get("http://127.0.0.1:8080/props").json()
out.append("chat_template:\n" + str(p.get("chat_template"))[:3000])
out.append("chat_template_caps: " + json.dumps(p.get("chat_template_caps"), ensure_ascii=False))
out.append("build_info: " + str(p.get("build_info")))
r = c.post("http://127.0.0.1:8080/apply-template", json={"messages": [
    {"role": "system", "content": "SYS"}, {"role": "user", "content": "你好"}]})
out.append("apply-template: " + repr(r.json().get("prompt")))
raw = ("<|im_start|>system\nYou are a helpful assistant.<|im_end|>\n"
       "<|im_start|>user\n用一句话回答：1+1等于几？<|im_end|>\n<|im_start|>assistant\n")
r = c.post("http://127.0.0.1:8080/completion", json={"prompt": raw, "n_predict": 48, "temperature": 0})
out.append("raw chatml completion: " + repr(r.json().get("content")))
open(__file__.replace(".py", ".out.txt"), "w", encoding="utf-8").write("\n".join(out) + "\n")
