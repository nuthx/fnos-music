import{L as e}from"./f4659a4e1e075ac63ff7e811ef164907-BsEvw26m.js";import{wt as t}from"./c0bc1e08f9743b2d50d5f1607503bf4e-CSmD-E74.js";import{Ar as n,C as r,D as i,M as a,Ma as o,Nr as s,S as c,T as l,Un as u,a as d,b as f,bo as p,d as m,f as h,h as g,i as _,ja as v,n as y,o as b,sr as x,t as ee,v as S,x as C}from"./5e884898da28047151d0e56f8dc62927-BwvE3acT.js";import{r as w,t as te}from"./da0806a6ffed3d49b83b9a7f05495833-CwmoaSYC.js";import{n as ne}from"./dfa7e87bb5d993cc918451c49832c376-CtycA5i4.js";var T=e(t(),1),re=`
  varying vec2 vUv;

  void main() {
    vUv = uv;
    gl_Position = vec4(position, 1.0);
  }
`,ie=`
  uniform float u_time;
  uniform vec2 u_resolution;
  uniform vec2 u_mouse;
  uniform vec3 u_colorCore;
  uniform vec3 u_colorFringe;
  uniform float u_isLightMode;
  varying vec2 vUv;

  vec3 mod289(vec3 x) { return x - floor(x * (1.0 / 289.0)) * 289.0; }
  vec2 mod289(vec2 x) { return x - floor(x * (1.0 / 289.0)) * 289.0; }
  vec3 permute(vec3 x) { return mod289(((x * 34.0) + 1.0) * x); }

  float snoise(vec2 v) {
    const vec4 C = vec4(
      0.211324865405187,
      0.366025403784439,
      -0.577350269189626,
      0.024390243902439
    );

    vec2 i = floor(v + dot(v, C.yy));
    vec2 x0 = v - i + dot(i, C.xx);
    vec2 i1 = (x0.x > x0.y) ? vec2(1.0, 0.0) : vec2(0.0, 1.0);
    vec4 x12 = x0.xyxy + C.xxzz;

    x12.xy -= i1;
    i = mod289(i);

    vec3 p = permute(
      permute(i.y + vec3(0.0, i1.y, 1.0)) +
      i.x + vec3(0.0, i1.x, 1.0)
    );

    vec3 m = max(
      0.5 - vec3(
        dot(x0, x0),
        dot(x12.xy, x12.xy),
        dot(x12.zw, x12.zw)
      ),
      0.0
    );

    m = m * m;
    m = m * m;

    vec3 x = 2.0 * fract(p * C.www) - 1.0;
    vec3 h = abs(x) - 0.5;
    vec3 ox = floor(x + 0.5);
    vec3 a0 = x - ox;

    m *= 1.79284291400159 - 0.85373472095314 * (a0 * a0 + h * h);

    vec3 g;
    g.x = a0.x * x0.x + h.x * x0.y;
    g.yz = a0.yz * x12.xz + h.yz * x12.yw;

    return 130.0 * dot(m, g);
  }

  void main() {
    vec2 uv = gl_FragCoord.xy / u_resolution.xy;
    vec2 st = uv - 0.5;

    st.x *= u_resolution.x / u_resolution.y;

    vec2 mouseOffset = (u_mouse - 0.5) * 0.05;
    st += mouseOffset;

    float n = snoise(st * 1.2 + u_time * 0.18);
    vec2 warpedUV = uv + vec2(n * 0.15);

    vec3 colOrange = vec3(0.98, 0.45, 0.08);
    vec3 colYellow = vec3(0.98, 0.80, 0.15);
    vec3 colPurple = vec3(0.35, 0.10, 0.70);
    vec3 colPink = vec3(0.90, 0.15, 0.45);

    vec2 pYellow = vec2(0.2 + sin(u_time * 0.32) * 0.12, -0.1 + cos(u_time * 0.26) * 0.11);
    vec2 pOrange = vec2(0.8 + cos(u_time * 0.38) * 0.12, -0.1 + sin(u_time * 0.30) * 0.11);
    vec2 pPink = vec2(0.7 + sin(u_time * 0.20) * 0.16, 0.30 + cos(u_time * 0.44) * 0.11);
    vec2 pPurple = vec2(0.3 + cos(u_time * 0.26) * 0.16, 0.40 + sin(u_time * 0.34) * 0.11);

    float wYellow = smoothstep(0.90, 0.0, distance(warpedUV, pYellow));
    float wOrange = smoothstep(1.00, 0.1, distance(warpedUV, pOrange));
    float wPink = smoothstep(0.80, 0.0, distance(warpedUV, pPink));
    float wPurple = smoothstep(0.90, 0.0, distance(warpedUV, pPurple));

    vec3 color = colYellow * (wYellow * 1.2)
               + colOrange * (wOrange * 1.0)
               + colPink * (wPink * 0.9)
               + colPurple * (wPurple * 1.1);

    float breath = 0.5 + 0.5 * sin(u_time * 0.55);
    float vFade = smoothstep(0.88 + breath * 0.06, 0.08, uv.y);
    color *= vFade;

    vec3 bg = mix(vec3(0.059), vec3(0.94, 0.95, 0.96), u_isLightMode);
    if (u_isLightMode > 0.5) {
      color = color * 0.5 + 0.3;
      color = mix(bg, color, vFade * 0.6);
    } else {
      color = mix(bg, color, 1.0);
    }

    color += (fract(sin(dot(uv, vec2(12.9898, 78.233))) * 43758.5453) - 0.5) * 0.015;

    gl_FragColor = vec4(color, 1.0);
  }
`,E=e=>({width:e.clientWidth||window.innerWidth,height:e.clientHeight||window.innerHeight}),D=(e,t)=>{let n=window.getComputedStyle(e),r=n.getPropertyValue(`--auth-shader-core`).trim()||`#ffffff`,i=n.getPropertyValue(`--auth-shader-fringe`).trim()||`#4a88ff`;return{core:new t.Color(r),fringe:new t.Color(i)}},O=(e,t)=>{let n=D(e.container,e.three);e.material.uniforms.u_colorCore.value.copy(n.core),e.material.uniforms.u_colorFringe.value.copy(n.fringe),e.material.uniforms.u_isLightMode.value=+(t===`light`)},ae=({containerRef:e,resolvedTheme:t})=>{let n=(0,T.useRef)(null),r=(0,T.useRef)(t);(0,T.useEffect)(()=>{r.current=t},[t]),(0,T.useEffect)(()=>{let t=!1,i=null;return(async()=>{if(!e.current)return;let a=await te(()=>import(`./c3104c139fdb7188d58221877ccba7d3-onVqr-Rc.js`),[]);if(t||!e.current)return;let o=e.current,s=new a.Scene,c=new a.OrthographicCamera(-1,1,1,-1,.1,10),l=new a.WebGLRenderer({alpha:!0,antialias:!0,powerPreference:`high-performance`});c.position.z=1;let{width:u,height:d}=E(o);l.setPixelRatio(Math.min(window.devicePixelRatio||1,2)),l.setSize(u,d,!1),l.domElement.className=`auth-background__canvas`,o.replaceChildren(l.domElement);let f=new a.PlaneGeometry(2,2),p=D(o,a),m=new a.ShaderMaterial({vertexShader:re,fragmentShader:ie,uniforms:{u_time:{value:0},u_resolution:{value:new a.Vector2(u,d)},u_mouse:{value:new a.Vector2(.5,.5)},u_colorCore:{value:p.core},u_colorFringe:{value:p.fringe},u_isLightMode:{value:+(r.current===`light`)}},transparent:!0,blending:a.NormalBlending}),h=new a.Mesh(f,m),g=new a.Vector2(.5,.5),_=new a.Clock;s.add(h);let v={camera:c,container:o,frameId:null,geometry:f,handleMouseMove:e=>{g.x=e.clientX/window.innerWidth,g.y=1-e.clientY/window.innerHeight},handleResize:()=>{let e=E(o);l.setPixelRatio(Math.min(window.devicePixelRatio||1,2)),l.setSize(e.width,e.height,!1),m.uniforms.u_resolution.value.set(e.width,e.height)},material:m,mesh:h,renderer:l,scene:s,targetMouse:g,three:a};n.current=v,O(v,r.current);let y=()=>{v.frameId=window.requestAnimationFrame(y),m.uniforms.u_time.value=_.getElapsedTime(),m.uniforms.u_mouse.value.lerp(v.targetMouse,.05),l.render(s,c)};window.addEventListener(`mousemove`,v.handleMouseMove),window.addEventListener(`resize`,v.handleResize),y(),i=()=>{window.removeEventListener(`mousemove`,v.handleMouseMove),window.removeEventListener(`resize`,v.handleResize),v.frameId!==null&&window.cancelAnimationFrame(v.frameId),s.remove(h),f.dispose(),m.dispose(),l.dispose(),l.forceContextLoss(),o.replaceChildren(),n.current===v&&(n.current=null)},t&&i()})(),()=>{t=!0,i?.()}},[e]),(0,T.useEffect)(()=>{let e=n.current;if(!e)return;let r=window.requestAnimationFrame(()=>{n.current===e&&O(e,t)});return()=>window.cancelAnimationFrame(r)},[t])},k=`Music     =     `,oe=8,se=150,ce=1400,le=60,ue=900,A=e=>new Promise(t=>window.setTimeout(t,e)),de=e=>{let[t,n]=(0,T.useState)({pre:`${k}${i[0]}`,post:``,showCursor:!1,iconFrame:1});return(0,T.useEffect)(()=>{if(!e)return;let t=!0,r=null,a=0,o=1,s=()=>{r===null&&(r=window.setInterval(()=>{o=o%oe+1,n(e=>({...e,iconFrame:o}))},se))},c=()=>{r!==null&&(window.clearInterval(r),r=null),o=1,n(e=>({...e,iconFrame:o}))};return(async()=>{for(await A(ue);t;){let e=`${k}${i[a]}`,r=`${k}${i[(a+1)%i.length]}`;if(n({pre:e,post:``,showCursor:!1,iconFrame:o}),await A(ce),!t||(s(),await A(2400),!t))break;let l=Math.max(e.length,r.length);for(let i=0;i<=l&&t;i+=1)n({pre:r.slice(0,i),post:e.slice(i+1),showCursor:i<l,iconFrame:o}),await A(le);c(),a=(a+1)%i.length,n({pre:r,post:``,showCursor:!1,iconFrame:1}),await A(200)}})(),()=>{t=!1,r!==null&&window.clearInterval(r)}},[e]),t},fe=()=>{let[e,t]=(0,T.useState)(`entering`);return(0,T.useEffect)(()=>{let e=window.setTimeout(()=>{t(`exiting`)},850),n=window.setTimeout(()=>{t(`done`)},1850);return()=>{window.clearTimeout(e),window.clearTimeout(n)}},[]),{phase:e,isPageReady:e===`done`}},j=!1,M=new Set,N=()=>j,P=()=>j,pe=e=>(M.add(e),()=>{M.delete(e)}),F=new v,I=F.rememberedLoginAccount(),L=F.rememberMe(),R=()=>{try{return o.read(I)?.trim()||``}catch{return``}},z=e=>{let t=e.trim();if(t)try{o.write(I,t)}catch{}},B=()=>{try{return o.read(L)===`true`}catch{return!1}},me=e=>{try{o.write(L,String(e))}catch{}},he=()=>{try{o.remove(I)}catch{}},V=e=>p(e)?e.trim():``,ge=e=>p(e)?e:``,H=({bootstrap:e,onAuthenticated:t,onNasLogin:n,onLoginFailure:r,onLoginSuccess:i,persistLoginAccount:o=!0})=>{let c=s(),[l,u]=(0,T.useState)(()=>({username:o?R():``,password:``,rememberMe:o&&B()})),[d,f]=(0,T.useState)(null),[_,v]=(0,T.useState)(!1);(0,T.useEffect)(()=>{e&&u(t=>({...t,username:p(t.username)&&t.username||p(e.suggestedUsername)&&e.suggestedUsername||``}))},[e]);let b=V(l.username),S=ge(l.password),C=b.length>0&&V(S).length>0;return{loginForm:l,loginError:d,isSubmittingLogin:_,canSubmitLogin:C,setLoginForm:u,submitLogin:async n=>{let s=n??e;if(!s?.initialized||!s.allowPasswordLogin){f(x(`routes.login.messages.passwordLoginUnavailable`,`当前环境尚未开放密码登录`));return}if(!C){f(x(`routes.login.messages.usernamePasswordRequired`,`请输入用户名和密码`));return}v(!0),f(null);try{let e=await m.passwordLogin({username:b,password:ee(S),deviceId:g()}),n=m.handleAuthenticatedUser(e);i?.(b),o&&(me(l.rememberMe),l.rememberMe?z(b):he()),y(c,n),t()}catch{(r?.(b)??!1)||a.error(x(`settings.users.messages.loginFailed`,`用户名或密码错误，请重试`))}finally{v(!1)}},startNasLogin:async()=>{f(null);try{await n()}catch(e){f(h(e))}}}},U=e=>Array.from(e).length,W=e=>e.trim(),_e=()=>{let{t:e}=n(),{locale:t}=u();return{validationLocale:t,getUsernameError:(0,T.useCallback)((t,n)=>{let r=U(W(t));return r<1?n?.validateEmpty||t.length>0?e(`routes.init.messages.usernameMinLength`,{count:1}):null:r>32?e(`routes.init.messages.usernameMaxLength`,{count:32}):null},[e]),getPasswordError:(0,T.useCallback)((t,n)=>{let r=U(t);return r===0&&!n?.validateEmpty?null:r<6?e(`routes.init.messages.passwordMinLength`,{count:6}):r>127?e(`routes.init.messages.passwordMaxLength`,{count:127}):null},[e]),getConfirmPasswordError:(0,T.useCallback)((t,n,r)=>!n&&!r?.validateEmpty||t===n?null:e(`routes.init.messages.passwordNotMatch`),[e])}},ve=()=>(0,T.useSyncExternalStore)(pe,P,P),G=`music-oauth-result`,K=`music-oauth-result-channel`,q=new v().oauthResultEvent(),ye=`music_auth_main`,J=e=>!e||typeof e!=`object`?!1:`source`in e&&e.source===G&&`eventId`in e&&typeof e.eventId==`string`&&`payload`in e&&!!e.payload&&typeof e.payload==`object`,be=e=>{let t=(0,T.useRef)(null);(0,T.useEffect)(()=>{let n=n=>{t.current!==n.eventId&&(t.current=n.eventId,e(n.payload))},r=null;typeof BroadcastChannel<`u`&&(r=new BroadcastChannel(K),r.addEventListener(`message`,e=>{J(e.data)&&n(e.data)}));let i=e=>{if(e.key===q&&e.newValue)try{let t=JSON.parse(e.newValue);J(t)&&(n(t),o.remove(q))}catch{}},a=e=>{e.origin===window.location.origin&&J(e.data)&&n(e.data)};return window.addEventListener(`storage`,i),window.addEventListener(`message`,a),()=>{r?.close(),window.removeEventListener(`storage`,i),window.removeEventListener(`message`,a)}},[e])},xe=e=>{if(typeof window>`u`)return!1;let t={source:G,eventId:`${Date.now()}-${Math.random().toString(36).slice(2,10)}`,payload:e},n=!1;try{if(typeof BroadcastChannel<`u`){let e=new BroadcastChannel(K);e.postMessage(t),e.close(),n=!0}}catch{}try{o.writeJson(q,t),n=!0,setTimeout(()=>{try{o.remove(q)}catch{}},5e3)}catch{}if(window.opener&&window.opener!==window)try{window.opener.postMessage(t,window.location.origin),n=!0}catch{}return n},Y={current:null},X=0,Se=()=>{let e=window.screenX+Math.max(0,(window.outerWidth-586)/2),t=window.screenY+Math.max(0,(window.outerHeight-840)/2);return[`width=586`,`height=840`,`left=${Math.round(e)}`,`top=${Math.round(t)}`,`popup=yes`,`resizable=yes`,`scrollbars=yes`].join(`,`)},Ce=e=>{let t=Y.current;t&&!t.closed&&t.close();let n=window.open(e,`music_oauth_login`,Se());return Y.current=n,n},we=()=>{let{t:e}=n(),t=(0,T.useCallback)(()=>{let e=Y.current;if(!e||e.closed){Y.current=null;return}e.close(),Y.current=null},[]);return{startOAuth:(0,T.useCallback)(async()=>{let n=X+1;if(X=n,ne){let e=await m.getNasOauthUrl();if(n!==X)return;window.location.replace(e);return}let r=window.name;window.name=ye;let i=Ce(`about:blank`);if(!i)throw window.name=r,Error(e(`routes.oauth.messages.flowFailed`));try{let e=await m.getNasOauthUrl();if(n!==X||i.closed||Y.current!==i)return;i.location.replace(e),i.focus()}catch{if(n!==X||Y.current!==i)return;throw window.name=r,t(),Error(e(`routes.oauth.messages.flowFailed`))}},[t,e]),closeOAuth:t,windowRef:Y}},Z=class extends Error{constructor(e){super(`Authentication bootstrap failed`,{cause:e}),this.name=`AuthBootstrapError`}},Te=e=>e instanceof Z,Ee=e=>e.initialized?e.currentUser?`/`:`/login`:`/welcome`,Q=e=>{let t=m.createDefaultBootstrap(e);return{...t,entryRoute:Ee(t)}},$=()=>Q({initialized:!0,currentUser:null,mode:`login`,suggestedUsername:``,linkedNasUsername:``,allowPasswordLogin:!0}),De=e=>e===`/login`||e===`/welcome`?e:null,Oe=async e=>{if(!(await b(e)).initialized)return Q({initialized:!1,currentUser:null,mode:`login`,suggestedUsername:``,linkedNasUsername:``,allowPasswordLogin:!1});if(!(await d(e)).serverGUID.trim())throw Error();let t=S()?await e.ensureQueryData(_({enabled:!0})):null;return Q({initialized:!0,currentUser:t,mode:`login`,suggestedUsername:t?.name||``,linkedNasUsername:``,allowPasswordLogin:!0})},ke=async({queryClient:e,pathname:t})=>{let n=r(t),i=l();if(C(t)){if(!i)throw w({to:`/login`,replace:!0});return{authBootstrap:$(),isAuthRoute:!0}}if(i&&c(t))throw w({to:f,replace:!0});if(n&&N())return{authBootstrap:$(),isAuthRoute:n};let a;try{a=await Oe(e)}catch(e){throw new Z(e)}if(!n){let e=De(a.entryRoute);if(e)throw w({to:e,replace:!0})}return{authBootstrap:a,isAuthRoute:n}};export{be as a,W as c,fe as d,de as f,xe as i,H as l,ke as n,ve as o,ae as p,we as r,_e as s,Te as t,N as u};