/** The heron: one drawing, four poses, lit from the side. Shared shapes are defined once and reused (the stage, the small phone versions, the sprites). */
import type { CSSProperties } from "react";

/** Hidden sheet of shared drawings: gradients, masks and the four poses. Rendered once, near the top of the page. */
export function HeronDefs() {
  return (
    <svg width="0" height="0" style={{ position: "absolute" }} aria-hidden="true" focusable="false">
<defs>
<pattern id="hatch" width="7" height="7" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><line x1="0" y1="0" x2="0" y2="7" stroke="currentColor" strokeOpacity=".28" strokeWidth="2"/></pattern>
<radialGradient id="eyeGlow"><stop offset="0" stopColor="#FFC4A8" stopOpacity=".95"/><stop offset=".3" stopColor="#FF5A2E" stopOpacity=".6"/><stop offset="1" stopColor="#FF5A2E" stopOpacity="0"/></radialGradient>
<radialGradient id="coinG" cx=".36" cy=".32" r=".85"><stop offset="0" stopColor="#FFE3D4"/><stop offset=".42" stopColor="#FF5A2E"/><stop offset="1" stopColor="#B8340F"/></radialGradient>
<radialGradient id="coinGlow"><stop offset="0" stopColor="#FF5A2E" stopOpacity=".75"/><stop offset=".5" stopColor="#FF5A2E" stopOpacity=".22"/><stop offset="1" stopColor="#FF5A2E" stopOpacity="0"/></radialGradient>
<radialGradient id="mistg"><stop offset="0" style={{stopColor:"var(--bg)"} as CSSProperties} stopOpacity=".95"/><stop offset=".55" style={{stopColor:"var(--bg)"} as CSSProperties} stopOpacity=".6"/><stop offset="1" style={{stopColor:"var(--bg)"} as CSSProperties} stopOpacity="0"/></radialGradient>
<linearGradient id="rfade" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stopColor="#fff" stopOpacity=".95"/><stop offset="1" stopColor="#fff" stopOpacity="0"/></linearGradient>
<mask id="rmask" maskUnits="userSpaceOnUse" x="-130" y="378" width="520" height="110"><rect x="-130" y="378" width="520" height="110" fill="url(#rfade)"/></mask>

{/* legs and body: shared. Strokes and fills take their colour from the element that draws them */}
<g id="sil-base">
 <path className="th3h-sk" style={{"--w":"3.4px"} as CSSProperties} d="M152 254 L147 320 L152 327 L146 378"/>
 <path className="th3h-sk" style={{"--w":"3.2px"} as CSSProperties} d="M178 258 L173 322 L179 329 L174 378"/>
 <path className="th3h-sf" d="M112 208 C116 190 160 176 212 184 C256 192 292 222 308 264 C294 262 282 266 264 260 C232 272 184 274 152 256 C126 244 110 228 112 208Z"/>
</g>
<g id="sil-stand"><use href="#sil-base"/>
 <path className="th3h-sk" style={{"--w":"9px"} as CSSProperties} d="M122 208 C90 194 82 158 112 136 C136 118 112 88 108 62"/>
 <path className="th3h-sk" style={{"--w":"13px"} as CSSProperties} d="M122 208 C96 196 88 176 98 158"/>
 <ellipse className="th3h-sf" cx="103" cy="50" rx="12" ry="6.5" transform="rotate(-12 103 50)"/>
 <path className="th3h-sf" d="M93 47 L22 62 L94 55Z"/>
 <path className="th3h-sk" style={{"--w":"1.7px"} as CSSProperties} d="M110 46 C132 34 158 36 184 52"/>
 <path className="th3h-sk" style={{"--w":"1.1px"} as CSSProperties} d="M112 51 C134 46 158 54 176 70"/>
</g>
<g id="sil-watch"><use href="#sil-base"/>
 <path className="th3h-sk" style={{"--w":"9px"} as CSSProperties} d="M118 204 C82 194 52 170 52 142 C52 124 62 112 56 98"/>
 <path className="th3h-sk" style={{"--w":"13px"} as CSSProperties} d="M120 204 C92 198 68 184 58 164"/>
 <ellipse className="th3h-sf" cx="53" cy="89" rx="13" ry="7.5" transform="rotate(-58 53 89)"/>
 <path className="th3h-sf" d="M43 91 L3 150 L55 97Z"/>
 <path className="th3h-sk" style={{"--w":"1.8px"} as CSSProperties} d="M62 80 C80 66 100 62 122 68"/>
 <path className="th3h-sk" style={{"--w":"1.2px"} as CSSProperties} d="M64 87 C84 82 102 86 116 98"/>
</g>
<g id="sil-strike"><use href="#sil-base"/>
 <path className="th3h-sk" style={{"--w":"9px"} as CSSProperties} d="M118 204 C88 216 72 246 48 284 C34 306 24 326 14 346"/>
 <path className="th3h-sk" style={{"--w":"13px"} as CSSProperties} d="M120 204 C94 214 80 232 66 254"/>
 <ellipse className="th3h-sf" cx="10" cy="353" rx="13" ry="7.5" transform="rotate(-48 10 353)"/>
 <path className="th3h-sf" d="M0 347 L-34 389 L17 360Z"/>
 <path className="th3h-sk" style={{"--w":"1.8px"} as CSSProperties} d="M22 344 C38 336 52 340 64 354"/>
</g>
<g id="sil-catch"><use href="#sil-base"/>
 <path className="th3h-sk" style={{"--w":"9px"} as CSSProperties} d="M122 208 C94 188 130 164 112 138 C98 118 112 94 106 66"/>
 <path className="th3h-sk" style={{"--w":"13px"} as CSSProperties} d="M122 208 C100 194 112 176 112 160"/>
 <ellipse className="th3h-sf" cx="103" cy="52" rx="12" ry="6.5" transform="rotate(-6 103 52)"/>
 <path className="th3h-sf" d="M93 49 L50 58 L94 58Z"/>
 <path className="th3h-sk" style={{"--w":"1.7px"} as CSSProperties} d="M112 48 C134 38 158 40 182 52"/>
 <path className="th3h-sk" style={{"--w":"1.1px"} as CSSProperties} d="M113 54 C134 50 156 56 172 68"/>
</g>
{/* folded wing, long scapular plumes: faint light catching the feather edges */}
<g id="wings"><path className="th3h-wf" d="M136 207 C178 190 244 204 294 248"/><path className="th3h-wf" d="M142 219 C184 207 240 220 284 254"/><path className="th3h-wf" d="M150 232 C190 224 234 234 270 258"/><path className="th3h-wf" d="M170 186 C206 188 244 202 274 226"/><path className="th3h-wf" d="M182 180 C220 184 262 204 296 238" opacity=".6"/><path className="th3h-wf" d="M124 214 C128 228 140 244 158 254" opacity=".7"/></g>
<g id="feet"><ellipse className="th3h-fr" cx="146" cy="378" rx="11" ry="2.6"/><ellipse className="th3h-fr" cx="174" cy="378" rx="11" ry="2.6"/><path className="th3h-hz" d="M-70 378 H320"/></g>

<g id="pose-stand">
 <g mask="url(#rmask)"><g className="th3h-refl" transform="translate(0 756) scale(1 -1)"><use href="#sil-stand" className="th3h-rim" style={{"--e":"3px"} as CSSProperties}/><use href="#sil-stand" className="th3h-bdy" transform="translate(1.7 2)" style={{"--e":"0px"} as CSSProperties}/></g></g>
 <use href="#sil-stand" className="th3h-halo" style={{"--e":"10px"} as CSSProperties}/><use href="#feet"/>
 <use href="#sil-stand" className="th3h-rim" style={{"--e":"3px"} as CSSProperties}/><use href="#sil-stand" className="th3h-bdy" transform="translate(1.7 2)" style={{"--e":"0px"} as CSSProperties}/>
 <use href="#wings"/><circle className="th3h-eyec" cx="97" cy="48" r="2"/>
</g>
<g id="pose-watch">
 <g mask="url(#rmask)"><g className="th3h-refl" transform="translate(0 756) scale(1 -1)"><use href="#sil-watch" className="th3h-rim" style={{"--e":"3px"} as CSSProperties}/><use href="#sil-watch" className="th3h-bdy" transform="translate(1.7 2)" style={{"--e":"0px"} as CSSProperties}/></g></g>
 <use href="#sil-watch" className="th3h-halo" style={{"--e":"10px"} as CSSProperties}/><use href="#feet"/>
 <use href="#sil-watch" className="th3h-rim" style={{"--e":"3px"} as CSSProperties}/><use href="#sil-watch" className="th3h-bdy" transform="translate(1.7 2)" style={{"--e":"0px"} as CSSProperties}/>
 <use href="#wings"/><circle className="th3h-eyec" cx="47" cy="84" r="2.3"/>
</g>
<g id="pose-strike">
 <g mask="url(#rmask)"><g className="th3h-refl" transform="translate(0 756) scale(1 -1)"><use href="#sil-strike" className="th3h-rim" style={{"--e":"3px"} as CSSProperties}/><use href="#sil-strike" className="th3h-bdy" transform="translate(1.7 2)" style={{"--e":"0px"} as CSSProperties}/></g></g>
 <use href="#sil-strike" className="th3h-halo" style={{"--e":"10px"} as CSSProperties}/><use href="#feet"/>
 <use href="#sil-strike" className="th3h-rim" style={{"--e":"3px"} as CSSProperties}/><use href="#sil-strike" className="th3h-bdy" transform="translate(1.7 2)" style={{"--e":"0px"} as CSSProperties}/>
 <use href="#wings"/><circle className="th3h-eyec" cx="5" cy="348" r="2.2"/>
 <path className="th3h-beam" d="M8 349 L-38 395"/>
 <ellipse className="th3h-rip" cx="-34" cy="384" rx="26" ry="5.5"/><ellipse className="th3h-rip" cx="-34" cy="384" rx="44" ry="9.5" opacity=".5"/>
</g>
<g id="pose-catch">
 <g mask="url(#rmask)"><g className="th3h-refl" transform="translate(0 756) scale(1 -1)"><use href="#sil-catch" className="th3h-rim" style={{"--e":"3px"} as CSSProperties}/><use href="#sil-catch" className="th3h-bdy" transform="translate(1.7 2)" style={{"--e":"0px"} as CSSProperties}/></g></g>
 <use href="#sil-catch" className="th3h-halo" style={{"--e":"10px"} as CSSProperties}/><use href="#feet"/>
 <use href="#sil-catch" className="th3h-rim" style={{"--e":"3px"} as CSSProperties}/><use href="#sil-catch" className="th3h-bdy" transform="translate(1.7 2)" style={{"--e":"0px"} as CSSProperties}/>
 <use href="#wings"/><circle className="th3h-eyec" cx="98" cy="49" r="2"/>
 <g className="th3h-hcoin"><circle className="th3h-cg" cx="36" cy="61" r="30" fill="url(#coinGlow)"/><circle cx="36" cy="61" r="12" fill="url(#coinG)"/><circle cx="36" cy="61" r="8.4" fill="none" stroke="#FFE3D4" strokeOpacity=".7" strokeWidth="1"/><path d="M36 55.5v11M39 57.5c-1.5-1.5-6-1.6-6 .9s6 1.6 6 4.1-4.6 2.4-6.2.7" fill="none" stroke="#FFF1E8" strokeWidth="1.5" strokeLinecap="round"/></g>
</g>
<linearGradient id="wfade" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stopColor="#fff" stopOpacity="0"/><stop offset=".25" stopColor="#fff"/><stop offset=".75" stopColor="#fff"/><stop offset="1" stopColor="#fff" stopOpacity="0"/></linearGradient><mask id="wmask" maskUnits="userSpaceOnUse" x="-130" y="380" width="530" height="110"><rect x="-130" y="380" width="530" height="110" fill="url(#wfade)"/></mask>
</defs>
    </svg>
  );
}

/** The big heron that stands at the side on wide screens. The page scroll decides which pose is shown. */
export function HeronStage() {
  return (
    <div id="stage" aria-hidden="true">
 <svg viewBox="-70 0 390 480" color="currentColor" aria-hidden="true">
  <use className="pose on" data-p="stand" href="#pose-stand"/><use className="pose" data-p="watch" href="#pose-watch"/><use className="pose" data-p="strike" href="#pose-strike"/><use className="pose" data-p="catch" href="#pose-catch"/>
  </svg>
 {/* The water and the eye move every frame, so they sit on their own layers: the heron itself is not repainted. */}
 <svg viewBox="-70 0 390 480" className="layer" aria-hidden="true">
  <g mask="url(#wmask)"><path className="wl" d="M-130 388 H400"/><path className="wl b" d="M-130 404 H400"/><path className="wl" d="M-130 424 H400"/><path className="wl b" d="M-130 448 H400"/><path className="wl" d="M-130 474 H400"/></g>
 </svg>
 <svg viewBox="-70 0 390 480" className="layer" aria-hidden="true">
  <g id="eyeg" style={{transform:"translate(97px,48px)"} as CSSProperties}><circle id="eg1" r="10" fill="url(#eyeGlow)"/><circle id="eg2" r="2" fill="#FFE5D8"/></g>
 </svg>
    </div>
  );
}

export type PoseName = "stand" | "watch" | "strike" | "catch";

/** A small heron for phones, where the big one is hidden. */
export function Mini({ pose }: { pose: PoseName }) {
  return (
    <svg className="mini" viewBox="-70 0 390 480" aria-hidden="true">
      <use href={`#pose-${pose}`} />
    </svg>
  );
}
