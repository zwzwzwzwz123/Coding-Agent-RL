"""CPU-only tokenizer helper for offline budget checks. Does not instantiate a model."""
from pathlib import Path
import hashlib
import json
import sys

def service():
    import tokenizers, jinja2
    from jinja2.sandbox import ImmutableSandboxedEnvironment
    root=Path(__file__).resolve().parents[1]/"models"/"Qwen3.5-4B"
    template=root/"chat_template.jinja"
    tok=root/"tokenizer.json"
    def fail(reason):raise ValueError(reason)
    engine=ImmutableSandboxedEnvironment(trim_blocks=True,lstrip_blocks=True,extensions=["jinja2.ext.loopcontrols"])
    engine.globals["raise_exception"]=fail
    render=engine.from_string(template.read_text(encoding="utf8"))
    encoder=tokenizers.Tokenizer.from_file(str(tok))
    def length(s):return len(encoder.encode(s,add_special_tokens=False).ids)
    print(json.dumps(dict(tokenizers=tokenizers.__version__,jinja2=jinja2.__version__,
                         inputs={p.name:hashlib.sha256(p.read_bytes()).hexdigest() for p in (tok,template)})),flush=True)
    for line in sys.stdin:
        messages=json.loads(line)
        assert messages[0]["role"]=="system" and messages[-1]["role"]=="user"
        replies=[length(m["content"]) for m in messages if m["role"]=="assistant"]
        # The final user message after submit does not trigger a new generation.
        prompts=[length(render.render(messages=messages[:i],enable_thinking=False,add_generation_prompt=True))
                 for i,m in enumerate(messages) if m["role"]=="assistant"]
        print(json.dumps(dict(replies=replies,prompts=prompts)),flush=True)

if __name__=="__main__":
    service()
