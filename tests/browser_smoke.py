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
    # Actual UI entry + real browser-computed colors; fixture never contacts Bilibili.
    themed=ctx.new_page();theme_errors=[];theme_net=[]
    themed.on("pageerror",lambda e:theme_errors.append(str(e)))
    themed.on("request",lambda req:theme_net.append(req.url))
    themed.emulate_media(color_scheme="dark")  # the site is explicitly light at first
    markup=html.replace('<span class="msg"></span>','<style>.msg{color:var(--v_text1,var(--text1))}</style><bili-rich-text class="msg"></bili-rich-text>')
    themed.set_content(markup)
    themed.add_style_tag(content="""
      :root {--bg1:#fff;--text1:#18191c;--text2:#61666d;--v_text1:var(--text1)}
      body {background:var(--bg1);color:var(--text1)}
      html.bili_dark {--bg1:#18191c;--text1:#e3e5e7;--text2:#a9b1ba}
      #fixture.third-party bili-comments {--bg1:#202735;--text1:#e4efff;--text2:#b2c3de;--v_text1:var(--text1);background:var(--bg1)}
    """)
    themed.add_script_tag(content=source.read_text(encoding="utf-8"))
    themed.get_by_role("button",name="查看这条回复所属的对话",exact=True).click()
    box=themed.get_by_role("dialog")
    line=box.locator(".bdv-dialog-preview-line").first
    expect(line).to_be_visible()
    def colors(tag, bg, fg):
        expect(box).to_have_attribute("data-bdv-theme",tag)
        expect(box).to_have_css("background-color",bg)
        expect(box).to_have_css("color",fg)
    white,black="rgb(255, 255, 255)","rgb(24, 25, 28)"
    colors("light",white,black);expect(line).to_have_css("color",black)
    themed.evaluate("qa.waiting()")
    expect(box.locator("article")).to_have_count(3)
    native=box.locator("article").first.locator("bili-rich-text");expect(native).to_have_css("color",black)
    box.locator("article").first.get_by_role("button",name="Reply",exact=True).click()
    editor=box.locator("textarea");editor.fill("保留输入")
    expect(editor).to_be_focused()
    themed.emulate_media(color_scheme="light")
    themed.evaluate("document.documentElement.classList.add('bili_dark')")
    bg,fg="rgb(24, 25, 28)","rgb(227, 229, 231)"
    colors("dark",bg,fg);expect(native).to_have_css("color",fg)
    for selector in ["textarea",".bdv-dialog-composer",".bdv-dialog-mention-panel",".bdv-dialog-emote-panel"]:
        expect(box.locator(selector)).to_have_css("background-color",bg)
    expect(editor).to_have_css("color",fg);expect(editor).to_have_value("保留输入");expect(editor).to_be_focused()
    # data-dark_mode marker with stale light tokens / native readable fallback.
    themed.evaluate("document.documentElement.classList.remove('bili_dark');document.body.setAttribute('data-dark_mode','true')")
    expect(box).to_have_attribute("data-bdv-theme","dark")
    expect(box).to_have_css("color","rgb(229, 231, 235)")
    expect(native).to_have_css("color","rgb(229, 231, 235)")
    # A third-party class on just the clicked comments wins over page-wide explicit light.
    themed.evaluate("document.body.setAttribute('data-dark_mode','false');document.querySelector('#fixture').classList.add('third-party')")
    colors("dark","rgb(32, 39, 53)","rgb(228, 239, 255)")
    expect(native).to_have_css("color","rgb(228, 239, 255)")
    # Stylesheet/CSSOM only, no class or new link to serve as a marker.
    themed.evaluate("""() => {document.querySelector('#fixture').classList.remove('third-party');document.body.removeAttribute('data-dark_mode');
        const sheet=new CSSStyleSheet();sheet.replaceSync(':root{--bg1:#232427;--text1:#e8e8eb;--v_text1:var(--text1)}');
        document.adoptedStyleSheets=[...document.adoptedStyleSheets,sheet];window.qa.sheet=sheet;}""")
    colors("dark","rgb(35, 36, 39)","rgb(232, 232, 235)")
    themed.evaluate("qa.sheet.replaceSync(':root{--bg1:#fff;--text1:#18191c;--v_text1:var(--text1)}')")
    colors("light",white,black);expect(native).to_have_css("color",black)
    expect(editor).to_have_value("保留输入")
    # No dark DOM flag; third-party paint overrides actual wrapper CSS, leaves stale platform tokens.
    themed.evaluate("qa.sheet.replaceSync('#fixture{background:#222a37} #fixture bili-comments{--v_text1:#e5edfc}')")
    colors("dark","rgb(34, 42, 55)","rgb(229, 237, 252)")
    expect(native).to_have_css("color","rgb(229, 237, 252)")
    # Legacy third-party data-theme and html.dark are retained in marker-only mode.
    themed.evaluate("qa.sheet.replaceSync('');document.documentElement.setAttribute('data-theme','dark')")
    expect(box).to_have_css("background-color",bg)
    themed.evaluate("document.documentElement.removeAttribute('data-theme');document.documentElement.classList.add('dark')")
    expect(box).to_have_attribute("data-bdv-theme","dark")
    themed.evaluate("document.documentElement.classList.remove('dark')")
    colors("light",white,black);expect(editor).to_have_value("保留输入")
    themed.keyboard.press("Escape");expect(box).to_have_count(0)
    assert theme_errors==[],theme_errors
    assert theme_net==[],theme_net
    print("PASS: 8 theme cases incl. native, marker-only, site light vs OS dark, comment-scoped third party, CSSOM/live switch, legacy selectors; native entry, first page, full rows, composer, popovers and preserved draft; 0 outbound requests")
    browser.close()
