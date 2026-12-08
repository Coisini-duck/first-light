// read-pins.js —— 从当前工程读出引脚的「位号 / 引脚号 / 引脚名 / 坐标 / 网络名」
//
// 用法（由嘉立创 EDA 桌面客户端的 CLI 执行，不是 node 脚本）：
//   lceda-pro invoke --session <id> --file scripts/read-pins.js
//   lceda-pro invoke --session <id> --file scripts/read-pins.js --args '{"refs":["U1","U2"]}'
//
// 输出：**每引脚一行**的扁平数组，与 tests/fixtures/lceda_555_pins.json 同构：
//   [{"sheet":"Schematic1/P1","ref":"U1","pin":"5","name":"BAT",
//     "x":390,"y":760,"dir":"right","net":"BAT_P"}, ...]
//
// 为什么必须是扁平结构：src/first_light/parser/cli_pins.py 的 load_pins_json()
// 按行取 ref/pin/name/net。早期版本这里输出的是按器件分组的嵌套结构
// （[{ref, pins:[...]}]），两边对不上，README 的快速开始会静默产出空工程。
// 解析器现在两种都能吃（_flatten_pins），但脚本仍然只产扁平结构，保持一致。
//
// `net` 是尽力而为：不同客户端版本对网络名的暴露方式不同，取不到就留空串，
// 解析器会把它当 NC 处理，**不会猜一个网络名**。引脚名（name）才是 GPIO 生成的关键。

const all = await eda.sch_PrimitiveComponent.getAll();
const wanted = (__CLI__ && __CLI__.args && __CLI__.args.refs) || null;

const targets = wanted && wanted.length
  ? all.filter((c) => wanted.includes(c.getState_Designator()))
  : all;

if (wanted) {
  const found = new Set(targets.map((c) => c.getState_Designator()));
  for (const ref of wanted) {
    if (!found.has(ref)) console.warn(`[read-pins] 未找到位号 ${ref}`);
  }
}

const result = [];

for (const component of targets) {
  const ref = component.getState_Designator();
  const id = component.getState_PrimitiveId();

  let sheet = '';
  try { sheet = component.getState_SheetName() || ''; } catch (e) { sheet = ''; }

  const pins = await eda.sch_PrimitiveComponent.getAllPinsByPrimitiveId(id);
  if (!pins || pins.length === 0) console.warn(`[read-pins] 位号 ${ref} 没有引脚`);

  for (const pin of pins || []) {
    let net = '';
    try {
      net = pin.net ?? pin.netName ?? (typeof pin.getState_Net === 'function' ? pin.getState_Net() : '');
    } catch (e) { net = ''; }

    result.push({
      sheet,
      ref,
      pin: pin.pinNumber ?? pin.number ?? '',
      name: pin.pinName ?? pin.name ?? '',
      x: pin.x,
      y: pin.y,
      dir: pin.dir ?? pin.direction ?? '',
      net: net || ''
    });
  }
}

return result;
