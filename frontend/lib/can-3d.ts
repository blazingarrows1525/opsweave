/**
 * Whether to draw in 3D at all: not with reduced motion, not without WebGL 2, and not when the
 * browser would have to draw it on the processor. `?3d=on` and `?3d=off` overrule all of that, for
 * tests and for graphics drivers we misjudge.
 */
export function can3D(): boolean {
  const asked = new URLSearchParams(window.location.search).get("3d");
  if (asked) return asked === "on";
  if (window.matchMedia("(prefers-reduced-motion: reduce)").matches) return false;
  const gl = document.createElement("canvas").getContext("webgl2", { failIfMajorPerformanceCaveat: true });
  if (!gl) return false;
  const info = gl.getExtension("WEBGL_debug_renderer_info");
  const name = String(gl.getParameter(info ? info.UNMASKED_RENDERER_WEBGL : gl.RENDERER));
  gl.getExtension("WEBGL_lose_context")?.loseContext();
  return !/swiftshader|llvmpipe|software|basic render/i.test(name);
}
