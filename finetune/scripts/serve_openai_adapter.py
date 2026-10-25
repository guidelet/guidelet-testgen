"""Serve a Gemma base model plus PEFT adapter through an OpenAI-style API."""

from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import os
import secrets
import time
import uuid
from typing import Any, Literal

from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, ConfigDict, Field, field_validator


MODEL_ID = os.environ.get("MODEL_ID", "google/gemma-4-E4B-it")
MODEL_NAME = os.environ.get("MODEL_NAME", "testgen-gemma4-e4b")
ADAPTER_PATH = os.environ.get("ADAPTER_PATH", "./final_adapter")
MODEL_API_KEY = os.environ.get("MODEL_API_KEY")
MAX_CONTEXT_TOKENS = int(os.environ.get("MAX_CONTEXT_TOKENS", "8192"))
MAX_OUTPUT_TOKENS = int(os.environ.get("MAX_OUTPUT_TOKENS", "2048"))


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Message(StrictModel):
    role: Literal["system", "user", "assistant"]
    content: str = Field(min_length=1, max_length=2_000_000)


class ResponseFormat(StrictModel):
    type: Literal["text", "json_object", "json_schema"] = "text"
    json_schema: dict[str, Any] | None = None


class ChatCompletionRequest(StrictModel):
    model: str = MODEL_NAME
    messages: list[Message] = Field(min_length=1, max_length=64)
    temperature: float = Field(default=0.0, ge=0.0, le=2.0)
    top_p: float = Field(default=1.0, gt=0.0, le=1.0)
    max_tokens: int = Field(default=1024, ge=1, le=MAX_OUTPUT_TOKENS)
    stream: bool = False
    response_format: ResponseFormat | None = None
    chat_template_kwargs: dict[str, Any] | None = None

    @field_validator("stream")
    @classmethod
    def streaming_is_not_supported(cls, value: bool) -> bool:
        if value:
            raise ValueError("streaming is not supported")
        return value


class Runtime:
    processor: Any = None
    model: Any = None
    torch: Any = None
    gpu_name: str | None = None
    load_seconds: float | None = None


runtime = Runtime()
generation_lock = asyncio.Lock()


WEB_UI = r"""<!doctype html>
<html lang="vi">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>TestGen Gemma 4</title>
  <style>
    :root { color-scheme: dark; --bg:#0b0e14; --panel:#131824; --line:#283044;
      --muted:#98a2b8; --text:#eef2ff; --accent:#7c9cff; --user:#233253;
      --assistant:#18231f; --danger:#ff7b7b; }
    * { box-sizing: border-box; }
    body { margin:0; min-height:100vh; background:var(--bg); color:var(--text);
      font:15px/1.5 Inter,ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif; }
    .app { display:grid; grid-template-columns:310px minmax(0,1fr); min-height:100vh; }
    aside { padding:22px; border-right:1px solid var(--line); background:#0f131d; }
    main { display:grid; grid-template-rows:auto 1fr auto; min-height:100vh; }
    h1 { margin:0; font-size:20px; letter-spacing:-.02em; }
    .subtitle,.hint,.meta { color:var(--muted); font-size:12px; }
    .status { display:flex; gap:8px; align-items:center; margin:16px 0 22px; color:var(--muted); }
    .dot { width:9px; height:9px; border-radius:50%; background:#6ee7a2; box-shadow:0 0 14px #6ee7a2; }
    label { display:block; margin:15px 0 6px; color:#cbd3e7; font-size:12px; font-weight:600; }
    input,textarea,select,button { font:inherit; }
    input,textarea,select { width:100%; color:var(--text); background:#0b0f18;
      border:1px solid var(--line); border-radius:10px; padding:10px 11px; outline:none; }
    input:focus,textarea:focus,select:focus { border-color:var(--accent); }
    textarea { resize:vertical; min-height:88px; }
    .row { display:grid; grid-template-columns:1fr 1fr; gap:10px; }
    button { border:1px solid var(--line); border-radius:10px; padding:10px 14px;
      color:var(--text); background:#1a2030; cursor:pointer; }
    button:hover { border-color:#4d5c7d; }
    button.primary { background:var(--accent); color:#081022; border-color:transparent; font-weight:700; }
    button:disabled { opacity:.55; cursor:not-allowed; }
    .side-actions { display:grid; grid-template-columns:1fr 1fr; gap:8px; margin-top:18px; }
    header { display:flex; align-items:center; justify-content:space-between; padding:16px 24px;
      border-bottom:1px solid var(--line); background:rgba(11,14,20,.88); backdrop-filter:blur(12px); }
    #messages { overflow:auto; padding:24px max(24px,calc((100% - 900px)/2)); }
    .empty { height:100%; display:grid; place-items:center; text-align:center; color:var(--muted); }
    .message { margin:0 0 18px; border:1px solid var(--line); border-radius:14px; overflow:hidden; }
    .message.user { background:var(--user); }
    .message.assistant { background:var(--assistant); }
    .message-head { display:flex; justify-content:space-between; padding:8px 13px;
      border-bottom:1px solid rgba(255,255,255,.07); color:#cbd3e7; font-size:12px; font-weight:700; }
    .message pre { margin:0; padding:14px; white-space:pre-wrap; overflow-wrap:anywhere;
      font:13px/1.55 ui-monospace,SFMono-Regular,Consolas,monospace; }
    .composer { padding:16px max(24px,calc((100% - 900px)/2)) 22px; border-top:1px solid var(--line); }
    .compose-row { display:grid; grid-template-columns:1fr auto; gap:10px; align-items:end; }
    #prompt { min-height:84px; max-height:240px; }
    #error { color:var(--danger); min-height:18px; margin-top:7px; font-size:12px; }
    .spinner { display:none; color:var(--muted); }
    .busy .spinner { display:inline; }
    @media (max-width:760px) {
      .app { grid-template-columns:1fr; }
      aside { border-right:0; border-bottom:1px solid var(--line); }
      main { min-height:70vh; }
    }
  </style>
</head>
<body>
<div class="app">
  <aside>
    <h1>TestGen Gemma 4</h1>
    <div class="subtitle">Fine-tuned E4B · RTX 5060 Ti</div>
    <div class="status"><span class="dot"></span><span id="health">Đang kiểm tra model…</span></div>

    <label for="token">Bearer token</label>
    <input id="token" type="password" autocomplete="off" placeholder="Dán API token">
    <div class="hint">Chỉ giữ trong session của tab này.</div>

    <label for="system">System prompt</label>
    <textarea id="system">You are a programming-contest test engineering assistant. Return exactly one JSON object only, with no Markdown fences.</textarea>

    <div class="row">
      <div><label for="temperature">Temperature</label><input id="temperature" type="number" value="0" min="0" max="2" step="0.1"></div>
      <div><label for="maxTokens">Max tokens</label><input id="maxTokens" type="number" value="1024" min="1" max="2048"></div>
    </div>

    <label for="format">Response format</label>
    <select id="format"><option value="json_object">JSON object</option><option value="text">Text</option></select>
    <div class="side-actions"><button id="clear">Xóa chat</button><button id="copy">Copy trả lời</button></div>
  </aside>

  <main>
    <header><strong>testgen-gemma4-e4b</strong><span class="spinner">Đang sinh…</span></header>
    <section id="messages"><div class="empty" id="empty"><div><h2>Gửi một yêu cầu để bắt đầu</h2><p>Ctrl + Enter để gửi nhanh.</p></div></div></section>
    <section class="composer">
      <div class="compose-row"><textarea id="prompt" placeholder="Dán đề bài hoặc nhập yêu cầu…"></textarea><button class="primary" id="send">Gửi</button></div>
      <div id="error"></div>
    </section>
  </main>
</div>

<script>
  const $ = id => document.getElementById(id);
  const history = [];
  let lastAnswer = '';
  const savedToken = sessionStorage.getItem('testgen_token');
  if (savedToken) $('token').value = savedToken;

  function addMessage(role, content, meta='') {
    $('empty').style.display = 'none';
    const box = document.createElement('article');
    box.className = `message ${role}`;
    const head = document.createElement('div'); head.className = 'message-head';
    const who = document.createElement('span'); who.textContent = role === 'user' ? 'Bạn' : 'Gemma';
    const info = document.createElement('span'); info.className = 'meta'; info.textContent = meta;
    head.append(who, info);
    const pre = document.createElement('pre'); pre.textContent = content;
    box.append(head, pre); $('messages').appendChild(box); box.scrollIntoView({behavior:'smooth'});
  }

  async function send() {
    const prompt = $('prompt').value.trim();
    const token = $('token').value.trim();
    if (!prompt) return;
    if (!token) { $('error').textContent = 'Cần nhập Bearer token.'; return; }
    sessionStorage.setItem('testgen_token', token);
    $('error').textContent = ''; $('send').disabled = true; document.body.classList.add('busy');
    addMessage('user', prompt); history.push({role:'user', content:prompt}); $('prompt').value = '';
    const messages = [];
    const system = $('system').value.trim();
    if (system) messages.push({role:'system', content:system});
    messages.push(...history);
    try {
      const response = await fetch('/v1/chat/completions', {
        method:'POST', headers:{'Content-Type':'application/json','Authorization':`Bearer ${token}`},
        body:JSON.stringify({model:'testgen-gemma4-e4b', messages,
          temperature:Number($('temperature').value), max_tokens:Number($('maxTokens').value),
          stream:false, response_format:{type:$('format').value}})
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.detail || JSON.stringify(data));
      lastAnswer = data.choices[0].message.content;
      history.push({role:'assistant', content:lastAnswer});
      const m = data.metrics || {}, u = data.usage || {};
      addMessage('assistant', lastAnswer, `${u.completion_tokens || 0} token · ${m.latency_seconds || '?'}s · ${m.tokens_per_second || '?'} tok/s`);
    } catch (error) {
      history.pop();
      $('error').textContent = error.message;
      addMessage('assistant', `Lỗi: ${error.message}`);
    } finally {
      $('send').disabled = false; document.body.classList.remove('busy'); $('prompt').focus();
    }
  }

  $('send').addEventListener('click', send);
  $('prompt').addEventListener('keydown', e => { if (e.key === 'Enter' && e.ctrlKey) send(); });
  $('clear').addEventListener('click', () => { history.length=0; lastAnswer=''; $('messages').replaceChildren($('empty')); $('empty').style.display='grid'; });
  $('copy').addEventListener('click', async () => { if (lastAnswer) await navigator.clipboard.writeText(lastAnswer); });
  fetch('/healthz').then(r => r.json()).then(x => $('health').textContent = x.status === 'ok' ? `${x.gpu} · sẵn sàng` : 'Model đang tải').catch(() => $('health').textContent='Không kết nối được');
</script>
</body>
</html>"""


def authenticate(authorization: str | None = Header(default=None)) -> None:
    if not MODEL_API_KEY:
        return
    prefix = "Bearer "
    supplied = authorization[len(prefix):] if authorization and authorization.startswith(prefix) else ""
    if not secrets.compare_digest(supplied, MODEL_API_KEY):
        raise HTTPException(status_code=401, detail="invalid or missing bearer token")


def load_model() -> None:
    started = time.perf_counter()
    import torch
    from peft import PeftModel
    from transformers import AutoModelForMultimodalLM, AutoProcessor, BitsAndBytesConfig

    if not torch.cuda.is_available():
        raise RuntimeError("CUDA GPU is required")
    dtype = torch.bfloat16 if torch.cuda.is_bf16_supported() else torch.float16
    quantization = BitsAndBytesConfig(
        load_in_4bit=True,
        bnb_4bit_quant_type="nf4",
        bnb_4bit_use_double_quant=True,
        bnb_4bit_compute_dtype=dtype,
        bnb_4bit_quant_storage=dtype,
    )
    processor = AutoProcessor.from_pretrained(MODEL_ID)
    base = AutoModelForMultimodalLM.from_pretrained(
        MODEL_ID,
        dtype=dtype,
        quantization_config=quantization,
        device_map={"": 0},
        low_cpu_mem_usage=True,
    )
    model = PeftModel.from_pretrained(base, ADAPTER_PATH, is_trainable=False)
    model.eval()
    model.config.use_cache = True
    runtime.processor = processor
    runtime.model = model
    runtime.torch = torch
    runtime.gpu_name = torch.cuda.get_device_name(0)
    runtime.load_seconds = round(time.perf_counter() - started, 3)


@asynccontextmanager
async def lifespan(_: FastAPI):
    await asyncio.to_thread(load_model)
    yield
    runtime.model = None
    runtime.processor = None


app = FastAPI(
    title="TestGen Gemma 4 E4B Adapter",
    version="1.0.0",
    lifespan=lifespan,
)


@app.get("/", response_class=HTMLResponse, include_in_schema=False)
def web_ui() -> str:
    return WEB_UI


@app.get("/healthz")
def health() -> dict[str, Any]:
    return {
        "status": "ok" if runtime.model is not None else "loading",
        "model": MODEL_NAME,
        "base_model": MODEL_ID,
        "gpu": runtime.gpu_name,
        "load_seconds": runtime.load_seconds,
    }


@app.get("/v1/models", dependencies=[Depends(authenticate)])
def models() -> dict[str, Any]:
    return {
        "object": "list",
        "data": [{"id": MODEL_NAME, "object": "model", "owned_by": "local"}],
    }


def _generate(body: ChatCompletionRequest) -> tuple[str, int, int, float]:
    torch = runtime.torch
    processor = runtime.processor
    model = runtime.model
    if model is None:
        raise HTTPException(status_code=503, detail="model is not loaded")

    messages = [message.model_dump() for message in body.messages]
    if body.response_format and body.response_format.type != "text":
        messages = [
            {
                "role": "system",
                "content": "Return exactly one JSON object with no Markdown fences or surrounding prose.",
            },
            *messages,
        ]
    template_kwargs = dict(body.chat_template_kwargs or {})
    template_kwargs["enable_thinking"] = False
    prompt = processor.apply_chat_template(
        messages,
        tokenize=False,
        add_generation_prompt=True,
        **template_kwargs,
    )
    tokenizer = processor.tokenizer
    encoded = tokenizer(prompt, add_special_tokens=False, return_tensors="pt")
    prompt_tokens = int(encoded["input_ids"].shape[1])
    if prompt_tokens + body.max_tokens > MAX_CONTEXT_TOKENS:
        raise HTTPException(
            status_code=400,
            detail=(
                f"prompt_tokens ({prompt_tokens}) + max_tokens ({body.max_tokens}) "
                f"exceeds context limit {MAX_CONTEXT_TOKENS}"
            ),
        )
    encoded = {key: value.to(model.device) for key, value in encoded.items()}
    generation_args: dict[str, Any] = {
        "max_new_tokens": body.max_tokens,
        "pad_token_id": tokenizer.pad_token_id or tokenizer.eos_token_id,
        "eos_token_id": tokenizer.eos_token_id,
        "do_sample": body.temperature > 0,
    }
    if body.temperature > 0:
        generation_args.update({"temperature": body.temperature, "top_p": body.top_p})
    torch.cuda.synchronize()
    started = time.perf_counter()
    with torch.inference_mode():
        output = model.generate(**encoded, **generation_args)
    torch.cuda.synchronize()
    elapsed = time.perf_counter() - started
    generated = output[0, prompt_tokens:]
    text = tokenizer.decode(generated, skip_special_tokens=True)
    return text, prompt_tokens, int(generated.numel()), elapsed


@app.post("/v1/chat/completions", dependencies=[Depends(authenticate)])
async def chat_completions(body: ChatCompletionRequest) -> dict[str, Any]:
    if body.model not in {MODEL_NAME, "local"}:
        raise HTTPException(status_code=404, detail=f"unknown model: {body.model}")
    async with generation_lock:
        text, prompt_tokens, completion_tokens, elapsed = await asyncio.to_thread(_generate, body)
    created = int(time.time())
    return {
        "id": "chatcmpl-" + uuid.uuid4().hex,
        "object": "chat.completion",
        "created": created,
        "model": MODEL_NAME,
        "choices": [{
            "index": 0,
            "message": {"role": "assistant", "content": text},
            "finish_reason": "stop",
        }],
        "usage": {
            "prompt_tokens": prompt_tokens,
            "completion_tokens": completion_tokens,
            "total_tokens": prompt_tokens + completion_tokens,
        },
        "metrics": {
            "latency_seconds": round(elapsed, 4),
            "tokens_per_second": round(completion_tokens / elapsed, 3) if elapsed else None,
        },
    }
