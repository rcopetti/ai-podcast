export function s16ToF32(buf: ArrayBuffer): Float32Array {
  const view = new DataView(buf)
  const out = new Float32Array(buf.byteLength / 2)
  for (let i = 0; i < out.length; i++) out[i] = view.getInt16(i * 2, true) / 32768
  return out
}
