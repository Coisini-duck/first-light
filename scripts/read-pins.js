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
// net 是尽力而为：取不到留空串，解析器按 NC 处理，不猜网络名。

const args = (__CLI__ && __CLI__.args) || {};
const wanted = args.refs || null;

const pages = await eda.dmt_Schematic.getAllSchematicPagesInfo();
const result = [];

for (const page of pages || []) {
  const uuid = page.uuid || page.pageUuid || page.id || page.pageId;
  if (!uuid) continue;
  try {
    await eda.dmt_EditorControl.openDocument(uuid);
  } catch (e) {
    console.warn(`[read-pins] 打开图页 ${page.name || uuid} 失败：${e && e.message}`);
    continue;
  }

  const comps = (await eda.sch_PrimitiveComponent.getAll()) || [];
  for (const c of comps) {
    const ref = c.getState_Designator && c.getState_Designator();
    if (!ref) continue;
    if (wanted && !wanted.includes(ref)) continue;

    const id = c.getState_PrimitiveId ? c.getState_PrimitiveId() : null;
    const pins = id ? await eda.sch_PrimitiveComponent.getAllPinsByPrimitiveId(id) : [];
    for (const p of pins || []) {
      result.push({
        sheet: page.name || '',
        ref,
        pin: p.pinNumber ?? p.number ?? '',
        name: p.pinName ?? p.name ?? '',
        x: p.x,
        y: p.y,
        dir: p.dir ?? p.direction ?? '',
        net: (p.net ?? p.netName ?? '') || ''
      });
    }
  }
}

return result;
