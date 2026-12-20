// read-pins.js —— 从当前工程读出引脚的「位号 / 引脚号 / 引脚名 / 坐标 / 网络名」
//
// 用法（由嘉立创 EDA 桌面客户端的 CLI 执行，不是 node 脚本）：
//   lceda-pro invoke --session <id> --code-file scripts/read-pins.js
//   lceda-pro invoke --session <id> --code-file scripts/read-pins.js --args '{"refs":["U1","U2"]}'
//
// 输出：每引脚一行的扁平数组，与 tests/fixtures/lceda_555_pins.json 同构。
//
// ⚠️ 2026-12-09 修的真 bug：**必须先激活图页**。
//    刚 open 的工程没有活动文档，直接调 sch_PrimitiveComponent.getAll() 会报
//    DOCUMENT_NOT_ACTIVE（"请先调用 dmt_EditorControl.openDocument"）。
//    图页列表在 eda.dmt_Schematic.getAllSchematicPagesInfo()，注意 dmt_* 挂在 eda 下，
//    不是全局变量——写成全局 DMT_Schematic 会 ReferenceError。
//
// ⚠️ 2026-12-20 真多页实测（two-page-mcu.eprj3，4.1.128）又抓到三个坑：
//    ① 刚 open 的工程第一次跑：getAllSchematicPagesInfo() 先返回 []（文档还在加载）→ 轮询等图页出现。
//    ② openDocument 之后 getAll() 可能还抛 DOCUMENT_NOT_ACTIVE / 返回空 → 轮询 + try/catch 直到有组件。
//    ③ 4.1.128 里引脚对象上没有 net 字段（p.net / p.netName 都是 undefined）→ 全表 net=""。
//       网络名从 eda.sch_Netlist.getNetlist() 取（components[*].props.Designator →
//       pinInfoMap[pin].net，网表跨页已合并）。**而且 getNetlist 要在图页打开之后调**，
//       一上来就调会拿到空串（JSON.parse 报 Unexpected end of JSON input）。

const args = (__CLI__ && __CLI__.args) || {};
const wanted = args.refs || null;
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

// 工程刚 open 时文档还在加载：getAllSchematicPagesInfo() 先返回 []（实测要等几秒）
let pages = [];
for (let i = 0; i < 60; i++) {
  pages = (await eda.dmt_Schematic.getAllSchematicPagesInfo()) || [];
  if (pages.length) break;
  await sleep(500);
}

const result = [];

for (const page of pages || []) {
  const uuid = page.uuid || page.pageUuid || page.id || page.pageId;
  if (!uuid) continue;

  // 图页还没加载完时 openDocument 可能失败，重试几次
  let opened = false;
  for (let k = 0; k < 6 && !opened; k++) {
    try {
      await eda.dmt_EditorControl.openDocument(uuid);
      opened = true;
    } catch (e) {
      await sleep(500);
    }
  }
  if (!opened) {
    console.warn(`[read-pins] 打开图页 ${page.name || uuid} 失败`);
    continue;
  }

  // 刚打开时 getAll() 会抛 DOCUMENT_NOT_ACTIVE / 返回空 —— 轮询等组件出现（最多 15 × 300ms）
  let comps = [];
  for (let i = 0; i < 15; i++) {
    await sleep(300);
    try {
      comps = (await eda.sch_PrimitiveComponent.getAll()) || [];
    } catch (e) {
      comps = [];
    }
    if (comps.length) break;
  }

  for (const c of comps) {
    const ref = c.getState_Designator && c.getState_Designator();
    if (!ref) continue;
    if (wanted && !wanted.includes(ref)) continue;

    const id = c.getState_PrimitiveId ? c.getState_PrimitiveId() : null;
    const pins = id ? await eda.sch_PrimitiveComponent.getAllPinsByPrimitiveId(id) : [];
    for (const p of pins || []) {
      const num = p.pinNumber ?? p.number ?? '';
      result.push({
        sheet: page.name || '',
        ref,
        pin: num,
        name: p.pinName ?? p.name ?? '',
        x: p.x,
        y: p.y,
        dir: p.dir ?? p.direction ?? '',
        net: (p.net ?? p.netName ?? '') || ''
      });
    }
  }
}

// 网表补 net（图页打开之后再调；跨页已合并）
try {
  const raw = await eda.sch_Netlist.getNetlist();
  const nl = typeof raw === 'string' ? JSON.parse(raw) : raw;
  const NET = {};
  for (const k of Object.keys((nl && nl.components) || {})) {
    const c = nl.components[k];
    const ref = c && c.props && c.props.Designator;
    if (!ref) continue;
    NET[ref] = NET[ref] || {};
    for (const pn of Object.keys(c.pinInfoMap || {})) {
      NET[ref][pn] = c.pinInfoMap[pn].net || '';
    }
  }
  for (const r of result) {
    if (!r.net) r.net = (NET[r.ref] && NET[r.ref][r.pin]) || '';
  }
} catch (e) {
  console.warn('[read-pins] 网表取不到，net 可能为空：' + (e && e.message));
}

return result;
