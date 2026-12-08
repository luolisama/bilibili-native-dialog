"""Optional offline browser test (requires Playwright + Chromium). No Bilibili login/network."""
import os
from pathlib import Path
from playwright.sync_api import sync_playwright, expect

source = Path(__file__).resolve().parents[1] / "bilibili-native-dialog.user.js"
html = r"""<!doctype html><html><head><meta charset="utf-8"></head><body><div id="fixture"></div><script>
window.qa = { mode: "hold", waiting: null, calls: [], cancelled: 0 };
const raw = n => ({rpid_str:String(n), oid:"42",type:"1", root_str:"1",dialog_str:"2",member:{uname:"用户"},content:{message:"回复样本 "+n}});
customElements.define('bili-comment-action-buttons-renderer',class extends HTMLElement{
  constructor(){super();this.attachShadow({mode:'open'}).innerHTML='<div id="reply"><button>Reply</button></div>';}
});
customElements.define('bili-comment-reply-renderer',class extends HTMLElement{
  constructor(){super();this.attachShadow({mode:'open'}).innerHTML='<span class="msg"></span><bili-comment-action-buttons-renderer></bili-comment-action-buttons-renderer>';}
  set data(v){this._reply=v;this.shadowRoot.querySelector('.msg').textContent=v.content.message;}
  get data(){return this._reply;}
});
const area=document.createElement('bili-comments');document.querySelector('#fixture').append(area);
const comments=area.attachShadow({mode:'open'});
const host=document.createElement('bili-comment-reply-renderer');host.data=raw(3);comments.append(host);
qa.reuse=(id,dialog)=>{host.data={...raw(id),dialog_str:dialog};host.append(document.createElement('span'));};
window.fetch=async(input,options={})=>{
 const u=new URL(input);if(u.pathname!='/x/v2/reply/dialog/cursor'||options.method==='POST')throw new Error('unexpected fixture request');
 const floor=Number(u.searchParams.get('min_floor'));qa.calls.push(floor);
 const make=(f,ids)=>({ok:true,json:async()=>({code:0,data:{cursor:{max_floor:f},dialog:{max_floor:4},replies:ids.map(raw)}})});
 if(floor===0)return make(2,[11,12]);
 if(qa.mode==='stalled')return make(2,[12]);
 if(qa.mode==='hold')await new Promise((done,fail)=>{qa.waiting=()=>{qa.waiting=null;done();};options.signal.addEventListener('abort',()=>{qa.cancelled++;qa.waiting=null;fail(new DOMException('Cancelled','AbortError'));},{once:true});});
 return make(4,[12,13]);
};
</script></body></html>"""

with sync_playwright() as p:
    browser=p.chromium.launch(executable_path=os.getenv('QA_CHROMIUM') or None)
    ctx=browser.new_context(offline=True)
    pg=ctx.new_page(); errors=[]; net=[]
    pg.on("pageerror",lambda e:errors.append(str(e)))
    pg.on("request",lambda req:net.append(req.url))
    pg.set_content(html); pg.add_script_tag(content=source.read_text(encoding="utf-8"))
    open_button=pg.get_by_role("button",name="查看这条回复所属的对话",exact=True)
    expect(open_button).to_have_count(1)
    open_button.click()
    dialog=pg.get_by_role("dialog")
    expect(dialog.get_by_text("用户：回复样本 11",exact=True)).to_be_visible()
    pg.evaluate("qa.waiting()")
    expect(dialog.locator("article")).to_have_count(3)
    expect(dialog.get_by_text("回复样本 13",exact=True)).to_be_visible()
    dialog.get_by_role("button",name="关闭对话列表").click()
    # Same DOM host, different comment. Old button must not open the old thread.
    pg.evaluate("qa.mode='stalled';qa.reuse(6,'4')")
    expect(open_button).to_have_attribute("data-bdv-key","1:42:1:4:6")
    expect(open_button).to_have_count(1)
    open_button.click()
    expect(dialog.locator("article")).to_have_count(2)
    retry=dialog.get_by_role("button",name="重新读取")
    expect(retry).to_be_visible()
    pg.evaluate("qa.mode='ok'");retry.click()
    expect(dialog.locator("article")).to_have_count(3)
    expect(dialog.get_by_role("button",name="重新读取")).to_have_count(0)
    pg.keyboard.press("Escape");expect(dialog).to_have_count(0)
    # Cancel while next page is pending. Reopen the same thread and freshly fetch it.
    pg.evaluate("qa.mode='hold';qa.reuse(8,'7')")
    expect(open_button).to_have_attribute("data-bdv-key","1:42:1:7:8")
    open_button.click()
    expect(dialog.get_by_text("用户：回复样本 11",exact=True)).to_be_visible()
    pg.keyboard.press("Escape");expect(dialog).to_have_count(0)
    assert pg.evaluate("qa.cancelled") == 1
    pg.evaluate("qa.mode='ok'");open_button.click()
    expect(dialog.locator("article")).to_have_count(3)
    assert pg.evaluate("qa.calls") == [0,3,0,3,0,3,0,3,0,3]
    assert errors == [],errors
    assert net == [],net
    print("PASS: 3 offline Chromium journeys; native English entry → immediate preview → full results; recycled host → partial history → retry; close/cancel → clean reopen; 0 outbound requests, 0 page errors")
    browser.close()
