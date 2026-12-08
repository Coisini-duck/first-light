const refs = __CLI__.args.refs;
const all = await eda.sch_PrimitiveComponent.getAll();
const result = [];

for (const ref of refs) {
  const component = all.find((item) => item.getState_Designator() === ref);
  if (!component) {
    result.push({ ref, error: 'not found' });
    continue;
  }

  const id = component.getState_PrimitiveId();
  const pins = await eda.sch_PrimitiveComponent.getAllPinsByPrimitiveId(id);
  result.push({
    ref,
    id,
    pins: pins.map((pin) => ({
      number: pin.pinNumber ?? pin.number,
      name: pin.pinName ?? pin.name,
      x: pin.x,
      y: pin.y
    }))
  });
}

return result;
