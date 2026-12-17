from playwright.sync_api import sync_playwright
from inspect_layout import ascii_art
import requests, json
BASE="http://127.0.0.1:5000"
sse=("event: sources\ndata: "+json.dumps([{"document":"compiler-notes.md","page":1,"score":0.71,"text":"Lexical analysis converts the character stream into a token stream."}])+"\n\n"
      +"data: "+json.dumps({"token":"Here is the tokenizer:\n\n```python\ndef fib(n):\n    if n < 2:\n        return n\n    return fib(n-1) + fib(n-2)\n\nprint(fib(10))\n```\n"})+"\n\n"
      +"event: done\ndata: "+json.dumps({"sources":[{"document":"compiler-notes.md","page":1,"score":0.71,"text":"Lexical analysis converts..."}],"complete":True})+"\n\n")
with sync_playwright() as p:
    b=p.chromium.launch(); page=b.new_page(viewport={"width":1440,"height":900})
    page.route("**/api/chat", lambda route: route.fulfill(status=200, headers={"Content-Type":"text/event-stream"}, body=sse))
    page.goto(f"{BASE}/chat?slug=demo", wait_until="networkidle")
    page.wait_for_timeout(800)
    page.fill("#input-chat","show me the tokenizer")
    page.click("#btn-chat-send")
    page.wait_for_timeout(1500)
    # DOM geometry dump
    t=page.evaluate("""() => {
        const o=[];
        document.querySelectorAll('.screen.active .panel, .screen.active .msg, .msg-row, .bubble, .avatar, .code-block, .msg-sources, .file-card').forEach(e=>{
            const r=e.getBoundingClientRect();
            if(r.width>1 && r.height>1){
                o.push({cls:(e.className||'').toString().slice(0,24), x:Math.round(r.x), y:Math.round(r.y), w:Math.round(r.width), h:Math.round(r.height)});
            }
        });
        return o;
    }""")
    print("=== GEOMETRY ===")
    for e in t:
        print(f"  {e['cls']:24} x={e['x']:4} y={e['y']:4} w={e['w']:4} h={e['h']:4}")
    page.screenshot(path="/tmp/filo-crawl/chat-demo-1440.png")
    print(ascii_art("/tmp/filo-crawl/chat-demo-1440.png", width=120))
    b.close()
