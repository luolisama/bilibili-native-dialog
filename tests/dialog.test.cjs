'use strict';
// Offline regression tests: run the shipped IIFE, using only local fixtures.
// Run: node --test tests/dialog.test.cjs
const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '..', 'bilibili-native-dialog.user.js'), 'utf8');
const anchor = '    init();';
assert.equal(source.split(anchor).length, 2);
const exposed = source.replace(anchor, anchor + '\n    globalThis.fixture = { state, init, scan, scanForMissedChanges, isReplyActionElement, insertDialogLink, fetchAllDialog, scheduleDialogRefresh, renderFirstPagePreview, appendLoadIssue };');
const info = { type: '1', oid: '42', root: '1', dialog: '2', rpid: '3' };
const reply = id => ({ rpid_str: String(id), content: { message: '评论 ' + id }, member: { uname: '用户 ' + id } });
const page = (floor, max, ...ids) => ({
    cursor: floor === undefined ? {} : { max_floor: floor },
    dialog: max === undefined ? {} : { max_floor: max },
    replies: ids.map(reply)
});

function element(tag = 'div') {
    const attrs = new Map();
    const events = new Map();
    const el = {
        nodeType: 1, localName: tag, children: [], dataset: {}, textContent: '', parentElement: null,
        isConnected: true, getAttribute: k => attrs.get(k) ?? null, setAttribute: (k,v) => attrs.set(k, String(v)),
        addEventListener: (k,v) => events.set(k,v),
        fire(k) { events.get(k)?.({ preventDefault(){}, stopPropagation(){}, key: '' }); },
        appendChild(c) { c.parentElement=this; this.children.push(c); return c; },
        append(...cs) { for (const c of cs) this.children.push(c); },
        replaceChildren(...cs) { this.children=[...cs]; },
        querySelectorAll() { return []; },
        remove() { if (this.parentElement) this.parentElement.children=this.parentElement.children.filter(c=>c!==this);this.isConnected=false; },
        insertAdjacentElement(where,c) { assert.equal(where, 'afterend'); this.parentElement.appendChild(c); },
        getRootNode() { return this.root || this; },
        closest(sel) { return sel === '#reply' && this.inReply ? el : null; }
    };
    return el;
}

function setup(responses = []) {
    let serial=0;
    const timers=new Map(), events=new Map(), calls=[];
    const document = {
        hidden:false, addEventListener:(k,v)=>events.set(k,v), getElementById:()=>({}),
        createElement: element, createDocumentFragment:()=>element('fragment'), querySelectorAll:()=>[]
    };
    const window={
        setInterval:()=>0, setTimeout:(f,ms)=>{const id=++serial;timers.set(id,{f,ms});return id;},
        clearTimeout:id=>timers.delete(id), addEventListener(){},
        customElements:{get() {return undefined;}}
    };
    const fetch = async (url, opts)=>{
        assert.equal(opts?.method ?? 'GET','GET'); // fixtures must never transmit a real mutation
        assert.equal(url.pathname,'/x/v2/reply/dialog/cursor');
        calls.push(url.searchParams.get('min_floor'));
        if (!responses.length) throw new Error('Unexpected request');
        let data=responses.shift();
        if (typeof data === 'function') data=await data(opts.signal);
        if (data instanceof Error) throw data;
        return {ok:true,json:async()=>({code:0,data})};
    };
    const scope={window,document,fetch,location:{href:'https://example.invalid/video/BVdemo',hostname:'example.invalid',pathname:'/video/BVdemo',search:''},
        Node:{ELEMENT_NODE:1,DOCUMENT_NODE:9,DOCUMENT_FRAGMENT_NODE:11},URL,URLSearchParams,AbortController,DOMException,queueMicrotask};
    vm.runInNewContext(exposed,scope,{filename:'bilibili-native-dialog.user.js'});
    const f=scope.fixture;
    // Do not advance the initial scan when testing unrelated functions.
    timers.clear(); f.state.scanTimer=null; f.state.fullScanPending=false;
    return {f,window,document,calls,timers,events};
}
const ids=xs=>Array.from(xs, r=>r.rpid);
const signal=()=>new AbortController().signal;

test('识别操作栏的 #reply，不依赖中英文本；旧版仍有文字回退', ()=>{
    const {f}=setup();
    const button=element('button');
    button.inReply=true; button.root={host:{localName:'bili-comment-action-buttons-renderer'}};
    for (const label of ['回复','Reply','回覆','Antworten']) { button.textContent=label; assert.equal(f.isReplyActionElement(button),true); }
    button.inReply=false; button.textContent='Reply'; assert.equal(f.isReplyActionElement(button),true);
    button.textContent='回复所有人'; assert.equal(f.isReplyActionElement(button),false);
    button.inReply=true;button.textContent='More';button.root={host:{localName:'other-widget'}};
    assert.equal(f.isReplyActionElement(button),false);
});
test('普通刷新及有 pending 的刷新都建立计时器', ()=>{
    const {f,timers}=setup(), panel={info,refreshTimer:null};
    f.state.activePanel=panel;
    f.scheduleDialogRefresh(panel,123,null,'3');
    assert.equal(timers.get(panel.refreshTimer).ms,123);
    const old=panel.refreshTimer; f.scheduleDialogRefresh(panel,10,null,'3');
    assert.equal(timers.has(old),false);
    const pending={attempts:0,timer:null};
    f.scheduleDialogRefresh(panel,0,pending);
    assert.equal(timers.get(pending.timer).ms,900);
});
test('复用同一条原生评论组件：清理旧入口；原评论从可用变为无对话时移除入口', ()=>{
    const {f}=setup();
    const host=element('bili-comment-reply-renderer'),root=element('shadow-root'),action=element('button');
    action.textContent='回复';host.shadowRoot=root;root.appendChild(action);
    root.querySelectorAll=s=>s==='*'?root.children:s==='.bdv-view-dialog'?root.children.filter(e=>e.className==='bdv-view-dialog'):[];
    const count=()=>root.children.filter(e=>e.className==='bdv-view-dialog');
    f.insertDialogLink(host,info); f.insertDialogLink(host,info); assert.equal(count().length,1);
    const first=count()[0];f.insertDialogLink(host,{...info,rpid:'6',dialog:'4'});assert.equal(count().length,1);
    assert.equal(first.isConnected,false);assert.match(count()[0].getAttribute('data-bdv-key'),/:4:6$/);
    f.insertDialogLink(host,null);assert.equal(count().length,0);
});
test('第二页返回前可读首屏；合并后按 rpid 去重，完整数据才命中缓存', async()=>{
    let release,started;
    const secondRequested=new Promise(r=>started=r);
    const {f,calls}=setup([page(2,4,1,2),()=>{started();return new Promise(r=>release=r);}]);
    let preview=[];const pending=f.fetchAllDialog(info,signal(),v=>preview=ids(v));
    await secondRequested;assert.deepEqual(preview,['1','2']);assert.equal(f.state.dialogCache.size,0);
    release(page(4,4,2,3));const result=await pending;
    assert.deepEqual(ids(result),['1','2','3']); assert.equal(result.incompleteReason,undefined);
    assert.equal(await f.fetchAllDialog(info,signal()),result);assert.deepEqual(calls,['0','3']);
});
for(const [label,bad] of [
    ['没有游标',page(undefined,6,3)],['卡住的游标',page(2,6,2)],['游标 null',page(null,6,3)],
    ['没有回复字段',{cursor:{max_floor:6},dialog:{max_floor:6}}],
    ['第二页网络失败',new Error('模拟断线')]
]){
    test(label+'：保留前页，标记不完整，立即重读能恢复',async()=>{
        const {f,calls}=setup([page(2,6,1,2),bad,page(6,6,1,2,3,4)]);
        const a=await f.fetchAllDialog(info,signal());assert.ok(a.incompleteReason);
        assert.deepEqual(ids(a).slice(0,2),['1','2']);assert.equal(f.state.dialogCache.size,0);
        const b=await f.fetchAllDialog(info,signal());assert.equal(b.incompleteReason,undefined);
        assert.deepEqual(ids(b),['1','2','3','4']);assert.equal(calls.length,3);
    });
}
test('明确的空列表能正常结束；首次请求出错不进缓存',async()=>{
    const {f}=setup([{cursor:{max_floor:0},dialog:{max_floor:0},replies:null}]);
    const rs=await f.fetchAllDialog(info,signal());assert.equal(rs.length,0);assert.equal(rs.incompleteReason,undefined);
    const {f:g}=setup([new Error('首请求断线')]);await assert.rejects(g.fetchAllDialog(info,signal()),/首请求断线/);
    assert.equal(g.state.dialogCache.size,0);
});
test('已知还有回复，但空页及游标无法前进，不能当作正常结束',async()=>{
    const {f}=setup([page(1,9,1),{replies:null,cursor:null,dialog:null}]);
    const x=await f.fetchAllDialog(info,signal());assert.ok(x.incompleteReason);assert.equal(f.state.dialogCache.size,0);
});
test('达到页数上限如实提示；不把截断结果缓存成完整历史',async()=>{
    const {f,calls}=setup(Array.from({length:100},(_,i)=>page(i+1,200,i+1)));
    const x=await f.fetchAllDialog(info,signal());assert.equal(x.length,100);assert.equal(x.pageLimit,true);
    assert.ok(x.incompleteReason);assert.equal(f.state.dialogCache.size,0);assert.equal(calls.length,100);
});
test('关闭弹窗后在途第二页中止，不写入缓存、不使用半截结果继续',async()=>{
    let start;const started=new Promise(r=>start=r);
    const {f}=setup([page(1,2,1),s=>{start();return new Promise((_,fail)=>s.addEventListener('abort',()=>fail(new DOMException('Cancelled','AbortError')),{once:true}));}]);
    const c=new AbortController();let renders=0;
    const task=f.fetchAllDialog(info,c.signal,()=>renders++);await started;c.abort();
    await assert.rejects(task);assert.equal(renders,1);assert.equal(f.state.dialogCache.size,0);
});
test('首屏预览只放文本；分页可重试，到达上限不显示无效重试',()=>{
    const {f}=setup(); const panel={body:element('div')};
    f.renderFirstPagePreview(panel,[{member:{uname:'甲'},content:{message:'<b>文字</b>'}}]);
    assert.equal(panel.body.children[0].children[1].textContent,'甲：<b>文字</b>');
    f.appendLoadIssue(panel,info,'没读完');const status=panel.body.children.at(-1);
    assert.equal(status.children.at(-1).textContent,'重新读取');
    f.appendLoadIssue(panel,info,'达到上限',false);assert.equal(panel.body.children.at(-1).children.length,0);
});
test('后台不轮询；前台仅复查活着的评论区，每分钟有一次全量兜底，切回即补扫',()=>{
    const {f,document,events}=setup();const alive=element('bili-comments'),gone=element('bili-comments');gone.isConnected=false;
    f.state.commentSections.add(alive);f.state.commentSections.add(gone);
    document.hidden=true;f.scanForMissedChanges();assert.equal(f.state.maintenanceTicks,0);
    document.hidden=false;f.scanForMissedChanges();
    assert.deepEqual(Array.from(f.state.pendingScanNodes),[alive]);assert.equal(f.state.commentSections.has(gone),false);
    for (let i=0;i<10;i++) f.scanForMissedChanges();
    assert.equal(f.state.fullScanPending,false);f.scanForMissedChanges();assert.equal(f.state.fullScanPending,true);
    f.state.fullScanPending=false;events.get('visibilitychange')();assert.equal(f.state.fullScanPending,true);
});

test('没有列表边界时不能把空响应缓存为已读完',async()=>{
    const {f}=setup([{replies:[],cursor:null,dialog:null}]);
    const x=await f.fetchAllDialog(info,signal());assert.ok(x.incompleteReason);assert.equal(f.state.dialogCache.size,0);
});
