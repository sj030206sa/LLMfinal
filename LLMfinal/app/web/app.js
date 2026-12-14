"use strict";
const view=document.querySelector("#view");
const notice=document.querySelector("#notice");
const labels={essential:"필수",conditional:"조건별",optional:"선택"};
const fields={days:"기간",nights:"숙박",activities:"활동",purposes:"목적",baggage:"수하물",special:"특별 조건",
  scope:"여행 구분",country:"국가",region:"여행지",people:"인원",season:"계절",laundry:"세탁"};
const rulesServer=location.port==="8772";
let screen="home",current=null,saved=[],performanceData=null,editMode=false,busy=false;
const drafts=new Map(), queued=new Map(), failed=new Map();
let packingJob=null, inFlight=null;
let planDraft={}, turnDraft="";
let filter={category:"",priority:"",check:"",source:""},lastQuestion="";
const h=(s)=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const str=(a)=>Array.isArray(a)? a.join(", "):String(a??"미정");
const name=(t)=>t.region||t.country||"여행";
const total=(a)=>a.length.toLocaleString("ko-KR");
const button=(text,attrs="",kind="")=>`<button type="button" class="btn ${kind}" ${attrs}>${text}</button>`;

async function request(path,body){
  const options=body===undefined?{}:{method:"POST",headers:{"Content-Type":"application/json","X-Packing-Client":"local"},
    body:JSON.stringify(body)};
  const response=await fetch(path,options);
  const data=await response.json();
  if(!response.ok) throw Object.assign(new Error(data.error||"요청을 완료하지 못했어요."),{status:response.status});
  return data;
}
// Catalog labels for display only. Keep raw model text and IDs for requests and storage.
const catalogDisplayNames=[
  "여권", "결제 수단", "신분증", "운전면허증", "국제운전 관련 증명서", "숙소 예약 확인서", "승차권", "공연 입장권",
  "여행보험 안내서", "회의 출입증", "학생증", "수하물 이름표", "서류 방수 파우치", "종이 일정표", "속옷", "양말",
  "반소매 상의", "긴소매 상의", "긴바지", "반바지", "잠옷", "셔츠", "정장 재킷", "정장 바지",
  "치마", "원피스", "카디건", "플리스", "보온 내의", "방한 외투", "바람막이", "운동복",
  "수영복", "래시가드", "등산 바지", "스키복", "앞치마", "작업복", "사이클 패드 바지", "공연 의상",
  "걷기 편한 신발", "등산화", "구두", "샌들", "아쿠아슈즈", "실내화", "자전거 클릿슈즈", "깔창",
  "예비 신발끈", "허리띠", "넥타이", "머리끈", "안경줄", "선글라스", "햇빛 가리개 모자", "손목시계",
  "칫솔", "치약", "치실", "칫솔 덮개", "샴푸", "린스", "비누", "세안제",
  "보습제", "입술 보호제", "빗", "면도기", "면도 거품", "샤워 타월", "수건", "손수건",
  "휴지", "물티슈", "손 세정제", "생리용품", "화장품 세트", "화장 제거제", "손톱깎이", "귀마개",
  "안대", "데오도란트", "샤워캡", "휴대전화", "휴대전화 충전기", "보조배터리", "플러그 어댑터", "노트북",
  "노트북 충전기", "마우스", "발표 리모컨", "영상 연결 젠더", "이어폰", "카메라", "카메라 배터리", "메모리 카드",
  "메모리 카드 리더", "삼각대", "교환 렌즈", "렌즈 천", "외장 저장장치", "전자책 단말기", "휴대용 스피커", "손목 기기 충전선",
  "휴대전화 방수팩", "탁상 거치대", "음성 녹음기", "개인 복용약", "개인 구급 파우치", "반창고", "거즈", "체온계",
  "여분 안경", "콘택트렌즈", "렌즈 세척액", "렌즈 케이스", "보청기", "보청기 전원", "지팡이", "무릎 보호대",
  "마스크", "약 보관함", "물병", "접이식 장바구니", "세탁 세제", "빨랫줄", "빨래집게", "빨랫감 주머니",
  "신발 주머니", "보냉 가방", "도시락통", "개인 수저", "물통 세척솔", "여행용 베개", "필기구", "수첩",
  "책", "짐 저울", "가방 자물쇠", "수선 키트", "테이프", "포장 완충재", "접이식 방석", "휴대용 독서등",
  "우산", "우비", "방수 바지", "배낭 레인커버", "방수 주머니", "방한 장갑", "목도리", "방한 모자",
  "손난로", "미끄럼 방지 덧신", "휴대용 선풍기", "부채", "자외선 차단제", "양산", "모기장", "방충망 모자",
  "텐트", "텐트 매트", "침낭", "야영 매트리스", "캠핑 랜턴", "헤드램프", "캠핑 의자", "캠핑 테이블",
  "캠핑 냄비", "설거지 통", "쓰레기 회수 봉투", "등산 스틱", "등산 배낭", "종이 등산 지도", "나침반", "수경",
  "수영모", "스노클", "오리발", "구명조끼", "스키 고글", "스키 헬멧", "스키 부츠", "스키 폴",
  "요가 매트", "배드민턴 라켓", "셔틀콕", "쌍안경", "스케치북", "색연필", "악기", "악보",
  "명함", "발표 자료 사본", "기저귀", "기저귀 교환 매트", "유아용 물컵", "젖병", "분유", "유모차",
  "아기띠", "애착 인형", "어린이 그림책", "휴대용 유아 식탁의자", "반려동물 이동장", "반려동물 사료"
];
function displayModelText(text){
  const nameFor=id=>catalogDisplayNames[Number(id.slice(2))-1];
  return String(text??"")
    .replace(/([\p{L}\p{N}])[ \t]*(?:\((IT\d{4})\)|（(IT\d{4})）)/gu,
      (full,word,asciiId,wideId)=>nameFor(asciiId||wideId)?word:full)
    .replace(/(?<![A-Za-z0-9_-])(IT\d{4})(?![A-Za-z0-9_-])(?:(이|가|은|는|을|를|과|와|으로|로)(?!\p{L}))?/gu,
      (full,id,particle)=>{
        const name=nameFor(id);
        if(!name)return full;
        const syllable=name.codePointAt(name.length-1)-0xac00;
        if(!particle||syllable<0||syllable>=11172)return name+(particle||"");
        const ending=syllable%28;
        const forms=["이가","은는","을를","과와"].find(pair=>pair.includes(particle));
        return name+(forms?forms[ending?0:1]:ending&&ending!==8?"으로":"로");
      });
}

function message(text="",error=false,waiting=false){
  notice.hidden=!text;
  notice.classList.toggle("error",error);
  notice.innerHTML=(waiting?'<span class="busy-line" aria-hidden="true"></span>':"")+h(text);
}
function saveCurrent(state){
  if(current?.profile.trip_id!==state.profile.trip_id){
    drafts.clear(); queued.clear(); failed.clear(); turnDraft="";
  }
  current=state;
  try{localStorage.setItem("jimgil-trip",state.profile.trip_id);}catch{}
}
function getId(){try{return localStorage.getItem("jimgil-trip");}catch{return null;}}
function render(preserve=true){
  const panels=new Map(preserve?[...view.querySelectorAll("[data-panel]")].map(d=>[d.dataset.panel,d.open]):[]);
  const active=document.activeElement;
  const item=active?.closest("[data-row]")?.dataset.row;
  const control=active?.matches("[data-check]")?"[data-check]":active?.matches("[data-packed-input]")?"[data-packed-input]":null;
  document.querySelectorAll(".top-inner nav button").forEach(a=>{
    if(a.dataset.tab===screen)a.setAttribute("aria-current","page");
    else a.removeAttribute("aria-current");
  });
  const pages={home,plan,list:checklist,scan:scanPage,turn:turnPage,tech};
  view.innerHTML=(rulesServer?'<aside class="note port-note"><b>기본 준비물 전용 서버</b> <a href="http://127.0.0.1:8773/">Gemma 추천 화면 열기</a></aside>':"")+pages[screen]();
  if(screen==="plan"&&!editMode){
    const form=view.querySelector("#travel");
    for(const [key,value] of Object.entries(planDraft))form.elements.namedItem(key).value=value;
  }
  view.setAttribute("aria-busy",String(busy));
  for(const panel of view.querySelectorAll("[data-panel]"))if(panels.has(panel.dataset.panel))panel.open=panels.get(panel.dataset.panel);
  if(preserve&&item&&control)view.querySelector(`[data-row="${CSS.escape(item)}"] ${control}`)?.focus({preventScroll:true});
}
function select(nameKey,items,selected){
  return `<select name="${nameKey}">${items.map(v=>`<option value="${h(v)}" ${v===selected?"selected":""}>${h(v)}</option>`).join("")}</select>`;
}
const landscape=`<svg viewBox="0 0 440 220" fill="none" aria-hidden="true">
  <path fill="#173F47" d="M0 0h440v220H0z"/>
  <g stroke="#427078" stroke-width="1" opacity=".75">
    <path d="M440 56C329 66 341 6 245 0M440 69c-120 6-112-60-226-69M440 85c-137 7-145-61-253-85M440 103c-147 7-176-76-286-103M440 119C278 125 246 46 117 0M440 136C265 143 219 62 85 0M440 151C247 155 196 80 51 0"/>
    <path d="M0 82c83-5 118 69 204 80 69 9 86 38 97 58M0 104c70-9 110 63 189 74 55 8 75 27 86 42M0 125c65-4 104 63 171 69 44 5 59 16 69 26M0 147c60 0 87 55 155 62 28 3 44 8 52 11M0 166c47 2 72 42 123 54"/>
  </g>
  <path d="M56 155c61 14 49-80 116-61 40 12 48 30 94 14 25-9 46-26 72-26" stroke="#D5EADE" stroke-width="2" stroke-dasharray="4 7" stroke-linecap="round"/>
  <circle cx="56" cy="155" r="6" fill="#D5EADE"/><circle cx="56" cy="155" r="13" stroke="#D5EADE" opacity=".6"/>
  <path d="M353 55c-10 0-18 8-18 18 0 14 18 34 18 34s18-20 18-34c0-10-8-18-18-18Z" fill="#E7B77A"/><circle cx="353" cy="73" r="6" fill="#173F47"/>
  <path d="M362 167l8 18-8-4-8 4 8-18Z" stroke="#D5EADE" stroke-width="1.4" stroke-linejoin="round"/>
</svg>`;
const iconPaths={
  home:"M3 11l9-8 9 8M5 10v10h14V10M10 20v-5h4v5",
  plan:"M12 3l2.5 6.5L21 12l-6.5 2.5L12 21l-2.5-6.5L3 12l6.5-2.5L12 3Z",
  list:"M9 6h11M9 12h11M9 18h11M3 6l1 1 2-2M3 12l1 1 2-2M3 18l1 1 2-2",
  scan:"M15.5 15.5L21 21M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0Z",
  turn:"M4 9h11a5 5 0 0 1 0 10H9M8 5L4 9l4 4",
  tech:"M4 4v16h16M8 16v-3m5 3V9m5 7V6"
};
const icon=key=>`<svg class="ui-icon" viewBox="0 0 24 24" aria-hidden="true" fill="none" stroke="currentColor" stroke-width="1.65" stroke-linecap="round" stroke-linejoin="round"><path d="${iconPaths[key]}"/></svg>`;
document.querySelectorAll(".top nav button").forEach(b=>b.insertAdjacentHTML("afterbegin",icon(b.dataset.tab)));
let keyboardNavigation=false;
document.addEventListener("pointerdown",()=>{keyboardNavigation=false;},true);
document.addEventListener("keydown",e=>{
  if(["Tab","Enter"," "].includes(e.key))keyboardNavigation=true;
},true);
function focusHeading(target){
  if(!keyboardNavigation||!target)return;
  target.tabIndex=-1;
  target.focus({preventScroll:true});
}
const features={
  plan:["AI 맞춤 준비물 추천","계절, 활동과 대여·비치 조건에 맞춰 여행 준비물을 추천해요.","맞춤 추천 열기"],
  list:["스마트 체크리스트","필요한 수량과 챙긴 수량을 비교하며 여행 준비 상태를 관리해요.","체크리스트 열기"],
  scan:["AI 누락 검사","목록 밖의 준비물 후보와 목록에 있는 품목의 부족 수량을 따로 확인해요.","누락 검사 열기"],
  turn:["자연어 일정 변경","여행 기간이나 활동이 바뀌면 한 문장으로 알리고 필요 수량을 다시 계산해요.","일정 변경 열기"]
};
function savedTrips(){
  return `<section class="card saved-card" tabindex="-1"><div class="card-head"><h2>저장된 여행</h2></div>
    <div class="saved">${saved.length?saved.map(t=>button(`<span><b>${h(name(t))}</b><small>${h(t.days)}일 일정</small></span><span aria-hidden="true">↗</span>`,`data-open="${h(t.trip_id)}"`)).join(""):'<p class="small empty-saved">추천을 받은 여행을 이곳에서 다시 열 수 있어요.</p>'}</div></section>`;
}
function home(){
  return `<section class="plan-hero home-hero">
    <div class="plan-intro"><p class="eyebrow">짐픽(JimPick) · 여행 준비 도우미</p>
    <h1>당신의 여행에<br>필요한 것만.</h1>
    <p>여행 조건을 알려주면 챙길 짐을 추천해요. 빠진 물건을 찾아보고 일정이 달라지면 준비 목록을 다시 맞춰보세요.</p>
    <div class="actions">${button(rulesServer?"여행 정보 입력":"AI 맞춤 추천 시작",'data-tab="plan"','primary')}${current?button("체크리스트 이어서 보기",'data-tab="list"'):""}</div></div>
    <div class="plan-art">${landscape}</div>
  </section>
  <section class="home-features" aria-labelledby="home-features-title">
    <div class="section-heading"><h2 id="home-features-title">짐픽으로 여행 준비하기</h2><p>품목별 추천 근거를 확인할 수 있고, Gemma 실행과 여행 정보 저장은 이 PC에서 이뤄져요.</p></div>
    <ul>${Object.entries(features).map(([key,[title,text,cta]])=>`<li>${icon(key)}<h3>${title}</h3><p>${text}</p>
      ${button(`${cta}<span aria-hidden="true"> →</span>`,`data-tab="${key}"`,"text-action")}</li>`).join("")}</ul>
  </section>
  <div class="columns home-bottom"><section class="home-flow"><h2>여행 준비 순서</h2><ol>
    <li><div><h3>여행 조건 입력</h3><p>여행지와 기간으로 시작해요.</p></div></li>
    <li><div><h3>추천과 근거 확인</h3><p>궁금한 품목의 이유와 가이드 근거를 펼쳐보세요.</p></div></li>
    <li><div><h3>짐 챙기고 목록 점검</h3><p>챙긴 수량을 기록하고 빠진 준비물을 확인하세요.</p></div></li>
  </ol></section><aside>${savedTrips()}</aside></div>`;
}
function planGuide(){
  return `<section class="card plan-guide">
    <h2>${icon("plan")} 여행 정보 입력 가이드</h2>
    <dl><dt>먼저 여행지와 기간을 입력하세요</dt><dd>여행지나 국가 중 하나와 여행 기간을 입력하면 시작할 수 있어요.</dd>
    <dt>계절과 활동을 알려주세요</dt><dd>같은 여행지라도 겨울 등산과 여름 도보 여행에는 서로 다른 준비물이 필요해요.</dd>
    <dt>대여·비치·제외 조건은 문장으로</dt><dd><blockquote>“숙소에 수건이 비치되어 있어요. 삼각대는 현지에서 빌릴 거예요.”</blockquote></dd></dl>
    <div class="guide-result"><h3>추천이 만들어지는 방식</h3><p>입력한 조건으로 자체 가이드를 검색한 뒤, Gemma 추천과 기본 품목을 정리하고 필요한 수량을 계산해요.</p></div>
  </section>`;
}
function plan(){
  const t=editMode&&current?current.profile:{};
  return `${pageHeading(editMode?"여행 조건 수정":"AI 맞춤 추천","여행지와 기간을 입력하세요. 활동과 특별 조건을 더하면 추천에 반영돼요.")}
  <div class="columns plan-columns">
    <section class="card travel-card" aria-labelledby="travel-title">
      <header class="card-head"><div><h2 id="travel-title">여행 정보</h2><p class="small">여행지와 기간만 있어도 시작할 수 있어요.</p></div>${button("예시 입력",'data-action="sample"','subtle')}</header>
      <form id="travel" class="form" autocomplete="off">
        <fieldset><legend>어디로 가나요? <span class="required">필수</span></legend>
          <div class="destination"><label>여행 구분${select("scope",["국내","해외"],t.scope||"국내")}</label>
          <label>여행지<input name="region" maxlength="100" value="${h(t.region)}" placeholder="예: 강원"></label>
          <label>국가<input name="country" maxlength="100" value="${h(t.country)}" placeholder="예: 대한민국"></label></div>
          <p class="field-help">여행지와 국가 중 하나만 입력해도 돼요.</p>
        </fieldset>
        <fieldset><legend>얼마나 머무나요?</legend>
          <div class="triple">
          <label><span>여행 기간 <span class="required">필수</span></span><span class="unit-field"><input type="number" inputmode="numeric" name="days" required min="1" max="365" value="${h(t.days??2)}"><span>일</span></span></label>
          <label><span>숙박 <small>선택</small></span><span class="unit-field"><input type="number" inputmode="numeric" name="nights" min="0" max="364" value="${h(t.nights??"")}" placeholder="예: 1"><span>박</span></span></label>
          <label><span>인원 <small>선택</small></span><span class="unit-field"><input type="number" inputmode="numeric" name="people" min="1" max="100" value="${h(t.people??"")}" placeholder="1"><span>명</span></span></label></div>
          <p class="field-help">예: 1박 2일은 기간 2일·숙박 1박이에요. 당일 여행은 0박, 미정이면 숙박을 비워주세요.</p>
        </fieldset>
        <fieldset class="form-extra"><legend>활동과 특별 조건 <small>선택</small></legend>
          <p class="field-help">계절, 예정 활동, 대여하거나 챙기지 않을 물건을 알려주면 추천에 반영해요.</p>
          <div class="form-extra-body">
          <div class="triple"><label>계절${select("season",["미정","봄","여름","가을","겨울"],t.season||"미정")}</label>
          <label>수하물${select("baggage",["미정","기내","위탁","혼합"],t.baggage||"미정")}</label>
          <label>세탁${select("laundry",["미정","가능","불가"],t.laundry||"미정")}</label></div>
          <div class="pair"><label>여행 목적<input name="purposes" maxlength="180" value="${h((t.purposes||[]).join(", "))}" placeholder="예: 관광, 출장"></label>
          <label>예정 활동<input name="activities" maxlength="180" value="${h((t.activities||[]).join(", "))}" placeholder="예: 사진촬영, 도보"></label></div>
          <label>특별 조건 <span class="field-help">예: 겨울에 등산과 사진 촬영을 할 예정이고 삼각대는 현지에서 빌릴 거예요.</span><textarea name="special" maxlength="600" placeholder="예: 겨울에 등산과 사진 촬영을 할 예정이고 삼각대는 현지에서 빌릴 거예요.">${h(t.special)}</textarea></label></div>
        </fieldset>
        <p class="field-error" id="travel-error" hidden></p>
        <div class="actions form-submit"><button class="btn primary" type="submit">${editMode?"변경하고 다시 추천받기":rulesServer?"기본 목록 만들기":"맞춤 준비물 추천받기"}<span aria-hidden="true"> →</span></button>
        ${editMode?button("취소",'data-tab="list"'):""}</div>
      </form>
    </section>
    <aside class="stack plan-aside">${planGuide()}${savedTrips()}</aside>
  </div>`;
}


const sourceLabel=i=>i.origin==="user"?"사용자 직접 추가":i.origin==="llm"?"Gemma 맞춤 추천":i.origin==="python_basic"?"Python 기본 추천":"추천 출처 미기록";
const proofFor=i=>i.evidence_status==="verified"&&i.evidence?.doc_id&&i.evidence?.chunk_id&&(i.evidence.quote||i.evidence.text)&&["llm","python_verified"].includes(i.evidence.origin)?i.evidence:null;
const conditionLabels={activity:"활동",exclude:"제외",rent:"대여",provided:"비치",uncertain:"확인 필요"};
const failureLabels={runtime_unavailable:"이 실행에서는 Gemma가 비활성화됐어요.",timeout:"Gemma 응답 시간이 초과됐어요.",
 connection:"Gemma 서버에 연결하지 못했어요.",http_error:"Gemma 서버 오류 응답",context_budget:"모델 컨텍스트 한도 초과",
 truncated:"모델 출력 잘림",invalid_json:"JSON 파싱 실패",invalid_schema:"추천 계약 검증 실패",runtime_error:"모델 실행 오류"};
function tracePanel(){
  const t=current.trace,a=current.items,profile=current.profile,q=t?.query,docs=current.search;
  const chosen=a.filter(i=>i.origin==="llm"&&(!t||t.gemma_ids.includes(i.id)));
  const proofs=a.filter(proofFor),own=proofs.filter(i=>i.evidence.origin==="llm").length;
  const conditions=t?.conditions||[];
  const lines=[
    ["여행 조건",`${h(profile.scope)} · ${profile.days}일 · ${h(profile.season)} · ${h((profile.activities||[]).join(", ")||"활동 미입력")}
      ${conditions.length?`<ul>${conditions.map(c=>`<li>${h(conditionLabels[c.status]||c.status)} · ${h(displayModelText(c.label))}</li>`).join("")}</ul>`:""}`],
    ["검색 질의",q?.origin==="llm"?`Gemma 생성<ul>${q.terms.map(x=>`<li>${h(x)}</li>`).join("")}</ul>`:
        q?.origin==="raw_fallback"?"원문 대체 질의 사용":"이 실행에는 질의 상세 기록이 없어요."],
    ["RAG 문서 검색",docs.length?`Python 검색<ul>${docs.map(d=>`<li>${h(d.title)} <small>${h(d.chunk_id)}</small></li>`).join("")}</ul>`:
        t?.retrieval?.status==="no_hits"?"검색 결과 없음":"표시할 검색 문단 없음"],
    ["개인 맞춤 품목",chosen.length?`<ul>${chosen.map(i=>`<li><b>${h(i.name)}</b> · ${h(displayModelText(i.reason))}${i.signal?`<br><small>${h(displayModelText(i.signal))}</small>`:""}</li>`).join("")}</ul>`:
        current.recommendation_status==="fallback"?"Gemma 추천 미완료":"이 결과에 포함된 Gemma 추가 품목이 없어요."],
    ["근거 및 제외 검증",`검증 근거 ${proofs.length}건 · Gemma 직접 선택 ${own}건 · Python 연결 ${proofs.length-own}건
      ${Object.keys(t?.exclusions||{}).length?`<br>제외 · ${Object.entries(t.exclusions).map(([k,v])=>`${h(conditionLabels[k]||k)} ${v}건`).join(" · ")}`:""}`],
    ["수량과 최종 목록",`Python 계산 · 준비물 ${a.length}개 · 수량 확인 ${a.filter(i=>i.quantity===null).length}개 · 검토 후보 ${current.pending.length}개
      ${Number.isFinite(t?.elapsed_s)?` · ${t.elapsed_s.toFixed(2)}초`:""}`],
  ];
  return `<details class="card trace-card" data-panel="trace"><summary>추천 과정 자세히 보기</summary><ol class="trace">
  ${lines.map(([title,body])=>`<li><h3>${title}</h3><div>${body}</div></li>`).join("")}</ol></details>`;
}
function evidence(e){
  if(!e)return "";
  return `<div class="evidence"><b>${h(e.title||e.doc_id)}</b><blockquote>${h(e.quote||e.text)}</blockquote>
    <p class="small">자체 작성 가이드 · ${h(e.doc_id)} / ${h(e.chunk_id)} · ${e.origin==="llm"?"Gemma 직접 선택":"Python 검증 후 연결"}</p></div>`;
}
function row(item){
  const id=h(item.id),draft=drafts.get(item.id),packed=draft??item.packed;
  const st=item.quantity===null?`필요 수량 확인 필요 · 챙김 ${item.packed}${h(item.unit)}`:
    `필요 ${item.quantity}${h(item.unit)} · 챙김 ${item.packed}${h(item.unit)} · <span class="${item.shortage?"short":""}">부족 ${item.shortage}${h(item.unit)}</span>`;
  const proof=proofFor(item);
  return `<article class="item ${item.complete?"done":""}" data-row="${id}">
  <div class="item-main">
    ${item.quantity===1?`<input type="checkbox" data-check="${id}" ${Number(packed)>=1?"checked":""} aria-label="${h(item.name)} 챙김">`:"<span></span>"}
    <div><div class="item-title">${h(item.name)} <span class="tag ${h(item.priority)}">${labels[item.priority]||"선택"}</span> ${item.complete?'<span class="item-done">준비 완료</span>':""}</div><div class="origins">${item.origin==="llm"?'<span class="origin gemma">Gemma 맞춤</span>':""}${proof?'<span class="origin rag">RAG 근거</span>':""}${item.user_added?'<span class="origin">사용자 직접 추가</span>':""}${item.quantity_overridden?'<span class="origin">사용자 지정 수량</span>':""}${item.quantity===null?'<span class="origin confirm">사용자 확인 필요</span>':""}</div><div class="small">${st}</div></div>
    <div class="qty"><label>챙긴 수량<input type="number" inputmode="numeric" min="0" max="10000" step="1" required data-packed-input="${id}" value="${h(packed)}" aria-label="${h(item.name)} 챙긴 수량"></label>
      ${failed.has(item.id)?button("다시 저장",`data-retry-pack="${id}"`):""}</div></div>
  <details class="item-details" data-panel="item-${id}"><summary>추천 이유·근거</summary>${item.origin==="python_basic"?`<p>${item.id==="IT0001"?"해외 일정에 필요한 기본 서류예요.":item.id==="IT0002"?"이동 중 사용할 기본 결제 수단이에요.":current.profile.nights>0?"숙박 일정의 기본 준비물이에요.":"기본 준비물 규칙이 적용됐어요."}</p>`:""}<p>${h(displayModelText(item.reason))}</p>
    ${item.signal?`<p>관련 조건 · ${h(displayModelText(item.signal))}</p>`:""}
    <p>${sourceLabel(item)}${item.user_confirmed?" · 사용자 확인":""}</p>
    ${evidence(proof)}</details><details class="item-details" data-panel="adjust-${id}"><summary>필요 수량 수정 · 제외</summary><label>필요 수량<input type="number" min="1" max="10000" data-required value="${h(item.quantity??1)}"></label>${button("필요 수량 저장",`data-custom="quantity" data-key="${id}"`)} ${item.quantity_overridden?button("기본 수량으로",`data-custom="automatic" data-key="${id}"`):""} ${button("목록에서 제외",`data-custom="exclude" data-key="${id}"`)}</details></article>`;
}
function lists(){
  const groups=new Map();
  for(const item of current.items){
    if(filter.source==="gemma"&&item.origin!=="llm"||filter.source==="basic"&&item.origin!=="python_basic"||
      filter.source==="rag"&&!proofFor(item)||filter.source==="confirm"&&item.quantity!==null)continue;
    if(filter.category&&filter.category!==item.category||filter.priority&&filter.priority!==item.priority||
      filter.check==="missing"&&!(item.shortage>0)||filter.check==="complete"&&!item.complete) continue;
    if(!groups.has(item.category))groups.set(item.category,[]);
    groups.get(item.category).push(item);
  }
  return [...groups.entries()].map(([label,items])=>`<h3 class="group-title">${h(label)}</h3>${items.map(row).join("")}`).join("")
    ||'<p class="empty">이 조건에 맞는 준비물이 없어요.</p>';
}
function candidate(r,isNew){
  return `<article class="candidate"><b>${h(r.name)}</b><div class="origins"><span class="origin confirm">사용자 확인 필요</span><span class="origin gemma">${sourceLabel(r)}</span></div><p class="small">${h(displayModelText(r.reason))}</p>${evidence(r.evidence)}
    ${button(isNew?"선택품으로 추가":"목록에 추가",`data-confirm="${h(r.id)}"`)}</article>`;
}
function diffView(){
  const d=current.diff;
  if(!d.conditions||!Object.keys(d.conditions).length)return "";
  const items=(a)=>a.map(x=>h(x.name)).join(", ")||"없음";
  return `<section class="card turn-result"><h2>최근 변경</h2>
  ${Object.entries(d.conditions).map(([k,v])=>`<div class="diff-row"><b>${h(fields[k]||k)}</b><span class="change-pair"><span><small>변경 전</small>${h(str(v[0]))}</span><span aria-hidden="true">→</span><span><small>변경 후</small>${h(str(v[1]))}</span></span></div>`).join("")}
  <p class="small">추가 · ${items(d.added)}<br>제외 · ${items(d.removed)}<br>챙긴 상태 유지 · ${h(d.retained)}개</p>
  ${d.changed.map(i=>`<div class="diff-row"><b>${h(i.name)}</b><span class="small">필요 ${h(str(i.before))} → ${h(str(i.after))} · 챙김 ${i.packed} · 부족 ${h(str(i.shortage_before))} → ${h(str(i.shortage_after))}${i.evidence_changed?" · 근거 갱신":""}${i.reason_changed?" · 이유 갱신":""}</span></div>`).join("")}</section>`;
}
function pageHeading(title,description,actions=""){
  return `<section class="hero page-heading"><div><h1>${title}</h1><p>${description}</p></div>${actions?'<div class="actions">'+actions+'</div>':""}</section>`;
}
function tripSummary(t){
  return `${h(name(t))} · ${h(t.scope)} · ${h(t.days)}일 / ${h(t.nights)}박 · ${h(t.season)} · 수하물 ${h(t.baggage)}`;
}
const emptyGuide={
  list:["수량과 준비 상태 관리","필요 수량과 실제 챙긴 수량을 비교하고, 궁금한 품목의 추천 이유와 근거를 펼쳐보세요.","체크하거나 수량을 수정하면 자동으로 저장돼요."],
  scan:["목록 누락과 수량 부족","AI 누락 검사는 목록에 없는 물건을 찾고, 부족 수량은 이미 목록에 있는 품목에서 더 챙길 수량을 보여줘요.","목록에 없는 카메라 배터리와, 이미 목록에 있는 양말의 부족분은 서로 다른 결과예요."],
  turn:["일정을 한 문장으로 변경","현재 일정의 기간, 활동, 목적 또는 수하물을 바꿀 수 있어요. 다시 계산한 필요 수량과 이미 챙긴 수량을 따로 확인할 수 있어요.","“여행 기간을 3일로 바꿔줘.”"]
};
function noTrip(key,title,description){
  const [guide,details,example]=emptyGuide[key];
  return `${pageHeading(title,description)}<div class="columns empty-layout"><section class="card empty-tool">
    <div class="tool-symbol">${icon(key)}</div><h2>먼저 여행을 선택하세요</h2>
    <p>${saved.length?"저장된 여행 목록에서 여행을 열거나 새 여행의 정보를 입력하세요.":"여행 정보를 입력하고 추천을 받으면 이 기능을 사용할 수 있어요."}</p>
    <div class="actions">${button("여행 정보 입력",'data-tab="plan"','primary')}${saved.length?button("저장된 여행에서 선택",'data-action="saved-trips"'):""}</div></section>
    <aside class="stack"><section class="card empty-guide"><h2>${guide}</h2><p>${details}</p><p class="sample-line">${example}</p></section>${savedTrips()}</aside></div>`;
}
function checklist(){
  if(!current)return noTrip("list","나의 체크리스트","필요 수량과 챙긴 수량을 한곳에서 확인하세요.");
  const t=current.profile,a=current.items,essential=a.filter(i=>i.priority==="essential"),conditional=a.filter(i=>i.priority==="conditional"),
    optional=a.filter(i=>i.priority==="optional"),known=[...essential,...conditional].filter(i=>i.quantity!==null),
    needed=known.filter(i=>i.shortage>0),done=known.filter(i=>i.complete).length;
  const option=(v,n)=>`<option value="${h(v)}">${h(n)}</option>`;
  return `${pageHeading("나의 체크리스트",tripSummary(t),button("조건 직접 수정",'data-action="edit"')+button("새 여행",'data-action="new"'))}
  ${current.recommendation_status==="fallback"?`<div class="warning" role="alert"><strong>Gemma 추천 미완료</strong><p>${h((rulesServer?failureLabels.runtime_unavailable:failureLabels[current.trace?.failure])||"저장된 상세 오류가 없어요.")} Python 기본 준비물을 표시합니다.</p></div>`:""}
  ${current.question?`<p class="warning">${h(displayModelText(current.question))}</p>`:""}
  <section class="card progress-card" aria-labelledby="progress-title">
    <div><h2 id="progress-title">준비 진행률</h2><p class="small">수량이 정해진 필수·조건별 품목 ${known.length}종</p><div class="progress-counts"><span>준비 완료 <b>${done}종</b></span><span>미완료 <b>${known.length-done}종</b></span></div></div>
    <div class="progress-track"><b>${known.length?Math.round(done/known.length*100)+"%":"—"}</b><progress value="${done}" max="${Math.max(1,known.length)}" aria-label="필수·조건별 준비 진행률"></progress><p class="small">수량 부족 품목 ${needed.length}종 · 수량 확인 필요 ${a.filter(i=>i.quantity===null).length}종</p></div>
  </section>
  <div class="summary">${[["전체",a],["필수",essential],["조건별",conditional],["선택",optional]].map(([k,v])=>`<div class="stat"><small>${k}</small><b>${total(v)}개</b></div>`).join("")}</div>
  <nav class="trip-tools" aria-label="여행 준비 도구">${button("AI 누락 검사",'data-tab="scan"','subtle')}${button("자연어 일정 변경",'data-tab="turn"','subtle')}</nav>
  <div class="columns list-columns"><div class="stack">
    <section class="card packing-sheet"><div class="card-head"><h2>${icon("list")} 체크리스트</h2><small>수량 부족 ${total(needed)}종</small></div>
      <p class="small save-help">체크하거나 수량을 바꾼 뒤 입력칸을 벗어나면 자동으로 저장돼요. Enter로도 저장할 수 있어요.</p>
      ${failed.size?'<p class="warning">저장하지 못한 변경이 있습니다. 해당 품목에서 다시 저장해주세요.</p>':""}
      <div class="filter"><label>카테고리<select data-filter="category">${option("","전체")}${[...new Set(a.map(i=>i.category))].map(c=>option(c,c)).join("")}</select></label>
      <label>중요도<select data-filter="priority">${option("","전체")}${Object.entries(labels).map(([k,v])=>option(k,v)).join("")}</select></label>
      <label>추천 출처<select data-filter="source">${option("","전체")}${option("basic","Python 기본")}${option("gemma","Gemma 맞춤")}${option("rag","RAG 근거")}${option("confirm","사용자 확인 필요")}</select></label><label>체크 상태<select data-filter="check">${option("","전체")}${option("missing","수량 부족")}${option("complete","준비 완료")}</select></label></div>
      <details class="item-details" data-panel="user-items"><summary>준비물 직접 추가 · 제외 목록</summary><label>품목명<input id="manual-name" maxlength="60"></label><label>필요 수량<input id="manual-count" type="number" value="1" min="1" max="10000"></label>${button("목록에 추가",'data-custom="add"')} ${(current.excluded||[]).map(i=>button(h(i.name)+" 복원",`data-custom="restore" data-key="${h(i.id)}"`)).join("")}</details><div id="items">${lists()}</div></section>
  </div><aside class="stack">
    ${tracePanel()}<details class="card trace-card" data-panel="guides"><summary>검색한 가이드</summary>
    ${current.search.map(r=>`<details class="candidate"><summary>${h(r.title)}</summary><p class="small">${h(r.doc_id)} / ${h(r.chunk_id)}</p><p>${h(r.text)}</p></details>`).join("")||'<p class="empty">표시할 검색 문단이 없어요.</p>'}</details>
  </aside></div>`;
}
function scanPage(){
  if(!current)return noTrip("scan","AI 누락 검사","현재 목록에서 빠진 준비물을 찾고, 이미 있는 품목의 부족 수량을 확인하세요.");
  const shortages=current.items.filter(i=>i.shortage>0);
  return `${pageHeading("AI 누락 검사",tripSummary(current.profile),button("체크리스트로",'data-tab="list"'))}
  <div class="columns scan-columns"><section class="card scan-card">
    <header class="card-head"><div><h2 id="gap-card" tabindex="-1">${icon("scan")} 목록에 빠진 물건</h2><p class="small">AI가 여행 조건과 현재 준비물 목록을 비교해 누락 후보를 제안해요.</p></div>
    ${button("목록 누락 검사",'data-action="scan"','primary')}</header>
    ${current.scan_trace?'<p class="scan-status">저장된 검사 결과</p>':""}
    ${current.candidates.length?current.candidates.map(r=>candidate(r,false)).join(""):`<p class="empty">${current.scan_trace?"추가할 등록 후보가 없어요.":"검사를 실행하면 이유와 함께 누락 후보를 확인할 수 있어요."}</p>`}
    ${current.pending.length?`<h3>미등록 검토 후보</h3>${current.pending.map(r=>candidate(r,true)).join("")}`:""}
  </section><aside class="card shortage-card">
    <h2>${icon("list")} 부족 수량 <span class="count">${shortages.length}종</span></h2>
    <p class="small">이미 체크리스트에 있는 품목의 필요 수량과 챙긴 수량을 비교한 결과예요.</p>
    ${shortages.length?`<ul class="shortage-list">${shortages.map(i=>`<li><b>${h(i.name)}</b><span>필요 ${i.quantity}${h(i.unit)} · 챙김 ${i.packed}${h(i.unit)} · <strong>부족 ${i.shortage}${h(i.unit)}</strong></span></li>`).join("")}</ul>`:'<p class="empty">현재 부족한 수량이 없어요.</p>'}
    ${button("챙긴 수량 수정",'data-tab="list"','subtle')}
  </aside></div>`;
}
function turnPage(){
  if(!current)return noTrip("turn","자연어 일정 변경","여행 일정이 달라지면 문장으로 수정할 수 있어요.");
  return `${pageHeading("자연어 일정 변경",tripSummary(current.profile),button("체크리스트로",'data-tab="list"'))}
  <div class="columns turn-columns"><section class="card turn-compose">
    <div class="card-head"><div><h2>${icon("turn")} 어떤 조건이 달라졌나요?</h2><p class="small">변경 후 필요 수량을 다시 계산하고, 이미 챙긴 수량은 유지해요.</p></div></div>
    <form class="form" id="turn"><label>바꿀 내용<textarea name="text" maxlength="400" required placeholder="예: 여행을 하루 더 늘려줘.">${h(turnDraft)}</textarea></label>
      <ul class="turn-examples"><li>여행 기간을 3일로 바꿔줘.</li><li>등산을 예정 활동에 추가해줘.</li><li>수하물을 기내로 바꿔줘.</li></ul>
      ${lastQuestion?`<p class="note">${h(displayModelText(lastQuestion))}</p>`:""}<div class="actions"><button class="btn primary" type="submit">변경 요청</button></div></form>
  </section><aside class="stack">${diffView()||'<section class="card turn-result"><h2>최근 변경</h2><p class="empty">변경 요청을 완료하면 여행 조건과 필요 수량의 차이가 표시돼요.</p></section>'}</aside></div>`;
}
function f1Graph(m,names){
  const rows=Object.keys(names);
  const slots=[0,.25,.5,.75,1];
  const delta=(a,b)=>"+"+(m[b].fixed_f1-m[a].fixed_f1).toFixed(3);
  return `<figure class="graph" aria-label="0에서 1 사이의 고정 분모 F1 비교">
  ${rows.map(k=>`<div class="barrow"><span>${names[k]}</span>
    <svg class="bar-plot bar-${k}" viewBox="0 0 1000 20" preserveAspectRatio="none" aria-hidden="true">
      <path d="M0 0V20 M250 0V20 M500 0V20 M750 0V20 M1000 0V20"></path>
      <rect width="${m[k].fixed_f1*1000}" height="14" y="3" rx="3"></rect></svg>
    <b>${m[k].fixed_f1.toFixed(3)}</b></div>`).join("")}
  <div class="barrow bar-axis" aria-hidden="true"><span></span><div>${slots.map(n=>`<span>${n}</span>`).join("")}</div><span></span></div>
  <figcaption class="score-changes">
    <span>LLM 적용 A→B <strong>${delta("A","B")}</strong></span>
    <span>RAG 추가 B→C <strong>${delta("B","C")}</strong></span>
    <span>규칙 대비 A→C <strong>${delta("A","C")}</strong></span>
  </figcaption></figure>`;
}
function tech(){
  const p=performanceData;
  if(!p)return '<section class="hero"><h1>기술·성능</h1></section><p>저장된 결과를 불러오는 중이에요.</p>';
  const m=p.modes,names={A:"A · Python 규칙 기반",B:"B · Python + LLM",C:"C · Python + LLM + RAG"};
  return `<section class="hero"><div><h1>기술·성능</h1><p>${h(p.split)}의 실제 측정 결과 · ${h(p.model)}</p></div></section>
    <div class="columns tech-columns"><div class="stack"><section class="card benchmark-card"><div class="card-head"><h2>추천 품질 · 고정 분모 F1</h2><span class="origin">개발 검증</span></div><p class="small">동일한 개발 사례 10건의 결과입니다. 최종 평가 결과는 포함하지 않습니다.</p>
      ${f1Graph(m,names)}</section>
      <section class="card"><h2>개발 실험 비교</h2><div class="table-wrap"><table><thead><tr><th scope="col">지표</th><th scope="col">A</th><th scope="col">B</th><th scope="col">C</th></tr></thead>
      <tbody>${[["특별 조건",v=>v.special.join("/")],["수량",v=>v.quantity.join("/")],["필수 누락",v=>v.missing_required],["중앙 응답",v=>v.median_s.toFixed(2)+"초"],["스키마 통과",v=>v.schema?v.schema+"/10":"해당 없음"]]
        .map(([k,fn])=>`<tr><th scope="row">${k}</th>${Object.values(m).map(v=>`<td>${h(fn(v))}</td>`).join("")}</tr>`).join("")}</tbody></table></div></section></div>
      <aside class="stack"><section class="card"><h2>추천이 만들어지는 과정</h2><div class="flow">
        <article><h3>입력 이해와 질의 생성</h3><p class="small">Gemma가 특별 조건을 해석하고 검색어를 만듭니다.</p></article>
        <article><h3>자체 가이드 검색</h3><p class="small">${h(p.method)} · 문서 ${p.docs}개 · Recall@3 ${p.search.recall_at_3.toFixed(2)} · Precision@3 ${p.search.precision_at_3.toFixed(2)}</p></article>
        <article><h3>개인화 추천과 검증</h3><p class="small">Gemma는 추가 품목을 고르고 Python은 수량과 근거를 검증합니다. 확정 근거 ${p.evidence.confirmed}건 중 Gemma 선택 ${p.evidence.llm}건, Python 연결 ${p.evidence.python}건입니다.</p></article>
      </div></section><section class="card"><h2>검증 범위</h2><p class="small">Prompt Engineering, ICL, 구조화 출력, RAG와 Multi-Turn을 사용합니다. A/B/C는 최종 평가 전 개발 사례 결과입니다. RAG를 추가했을 때의 점수 상승은 한랭 촬영 사례 한 건에서 나왔습니다.</p>
      <details class="metric-help"><summary>지표 설명</summary><dl>
      <dt>고정 분모 F1</dt><dd>추천의 정밀도와 재현율을 함께 평가한 뒤, 응답 실패를 0점으로 포함해 개발 사례 10건으로 평균한 값이에요.</dd>
      <dt>Recall@3</dt><dd>관련 정답 문서 중 검색 상위 3개에서 찾은 문서의 비율이에요.</dd>
      <dt>Precision@3</dt><dd>검색 상위 3개 자리 중 관련 정답 문서가 차지한 비율이에요.</dd>
      </dl></details></section>
      <section class="card model-notes"><h2>모델과 검증 범위</h2><p class="small">개발 10건의 초기 Qwen3-8B 비교에서 Gemma의 구조화 출력 통과는 9/10, Qwen은 5/10이었습니다. 두 모델 모두 초기 통과 기준에는 미달했으며, 출력 안정성·응답 시간·메모리 여유를 종합해 Gemma를 선택했습니다. Windows 10의 GTX 1070에서 실행을 확인했습니다.</p>
      <p class="small">별도 실험에서 Self-Correction은 D02 응답이 잘려 상시 적용을 보류했습니다. 네이티브 Function Calling은 일정 변경 호출을 생성했으나, 서비스에서는 Python이 검증한 구조화 명령을 사용합니다.</p>
      <dl><dt>목록 누락 검사 F1</dt><dd>0.833</dd><dt>Multi-Turn 최종 상태 일치</dt><dd>11/11</dd><dt>개발 회귀 테스트</dt><dd>42건 통과</dd></dl>
      <p class="small">의미 누락 검사에 과다 제안 사례가 있었고, 복합 조건에서는 해석이 일부 불완전했습니다.</p></section></aside></div>`;
}
function filterValues(){
  view.querySelectorAll("[data-filter]").forEach(s=>s.value=filter[s.dataset.filter]);
}
function switchTo(tab){
  if(tab===screen&&!editMode)return;
  if(screen==="plan"&&!editMode){
    const form=view.querySelector("#travel");
    if(form)planDraft=Object.fromEntries(new FormData(form));
  }
  screen=tab;editMode=false;render(false);filterValues();
  if(tab==="tech"&&!performanceData){
    request("/api/performance").then(x=>{performanceData=x;if(screen==="tech")render();}).catch(e=>message(e.message,true));
  }
}
async function action(work,loading){
  if(busy)return;
  if(packingJob||failed.size){
    message(failed.size?"저장하지 못한 수량을 먼저 다시 저장해주세요.":"수량을 저장하는 중이에요. 완료되면 다시 시도해주세요.",Boolean(failed.size),Boolean(packingJob));
    return;
  }
  busy=true;
  let succeeded=false;
  const trigger=document.activeElement;
  const rowId=trigger?.closest("[data-row]")?.dataset.row;
  const selector=trigger?.matches("[data-check]")?"[data-check]":trigger?.matches("[data-packed-input]")?"[data-packed-input]":null;
  view.setAttribute("aria-busy","true");
  view.querySelectorAll("button,input,select,textarea").forEach(n=>n.disabled=true);
  message(loading,false,true);
  try{await work();succeeded=true;}catch(e){message(e.message,true);}
  finally{
    busy=false;
    view.setAttribute("aria-busy","false");
    view.querySelectorAll("button,input,select,textarea").forEach(n=>n.disabled=false);
    if(succeeded)filterValues();
    if(rowId&&selector)view.querySelector(`[data-row="${CSS.escape(rowId)}"] ${selector}`)?.focus({preventScroll:true});
  }
}
async function mutate(url,extra){
  const keys=current?{id:current.profile.trip_id,revision:current.revision}:{};
  const data=await request(url,{...keys,...extra});
  if(data.state)saveCurrent(data.state);
  return data;
}
function setScreen(tab){switchTo(tab);window.scrollTo(0,0);focusHeading(view.querySelector("h1"));}
function profile(form){
  const f=new FormData(form),v=Object.fromEntries(f);
  const words=(s)=>[...new Set(s.split(",").map(x=>x.trim()).filter(Boolean))];
  const p={scope:v.scope,days:Number(v.days),season:v.season,region:v.region.trim(),purposes:words(v.purposes),
    activities:words(v.activities),baggage:v.baggage,laundry:v.laundry,special:v.special.trim()};
  if(v.country.trim())p.country=v.country.trim();
  if(v.nights!=="")p.nights=Number(v.nights);
  if(v.people!=="")p.people=Number(v.people);
  if(!p.region&&!p.country){form.elements.region.focus();throw new Error("여행지 또는 국가를 입력해주세요.");}
  if(p.nights>=p.days){form.elements.nights.focus();throw new Error("숙박은 여행 기간보다 짧아야 해요.");}
  return p;
}
document.addEventListener("click",e=>{
  const b=e.target.closest("button");
  if(!b||busy)return;
  if(b.dataset.custom){
    if(packingJob||drafts.size){message("챙긴 수량의 저장을 마친 뒤 수정해주세요.",true);return;}
    const op=b.dataset.custom, item=b.dataset.key, entry=current.items.find(i=>i.id===item);
    if(op==="exclude" && entry?.priority==="essential" && !window.confirm("필수 준비물을 제외할까요? 제외 목록에서 복원할 수 있어요."))return;
    const name=op==="add"?document.getElementById("manual-name").value:undefined;
    const quantity=op==="add"?document.getElementById("manual-count").valueAsNumber:op==="quantity"?b.closest("article").querySelector("[data-required]").valueAsNumber:undefined;
    action(async()=>{await mutate("/api/customize",{action:op,item,name,quantity});render();message("준비물 변경을 저장했어요.");},"저장 중이에요.");
    return;
  }
  if(b.dataset.retryPack){
    const input=b.closest(".qty").querySelector("input");
    savePackedInput(input);
    return;
  }
  if(packingJob&&(b.dataset.tab||b.dataset.action==="edit"||b.dataset.action==="new")){message("수량을 저장하는 중이에요.",false,true);return;}
  if(b.dataset.tab){setScreen(b.dataset.tab);message();return;}
  if(b.dataset.open){action(async()=>{
    saveCurrent((await request("/api/state?id="+encodeURIComponent(b.dataset.open))).state);
    filter={category:"",priority:"",check:"",source:""};lastQuestion="";setScreen("list");message();
  },"저장된 여행을 불러오고 있어요.");return;}
  if(b.dataset.action==="saved-trips"){
    const card=view.querySelector(".saved-card");
    (card.querySelector("button")||card).focus({preventScroll:true});
    card.scrollIntoView({block:"nearest"});
    return;
  }
  if(b.dataset.action==="sample"){
    const f=document.querySelector("#travel");
    for(const [k,v] of Object.entries({region:"강원",country:"대한민국",scope:"국내",days:2,nights:1,
      season:"겨울",people:1,purposes:"관광",activities:"사진촬영",special:"눈밭에서 개인 카메라로 촬영해요. 삼각대는 빌려요."})) f.elements[k].value=v;
  }
  if(b.dataset.action==="edit"){screen="plan";editMode=true;render(false);window.scrollTo(0,0);view.querySelector("[name=region]").focus({preventScroll:true});}
  if(b.dataset.action==="new"){planDraft={};setScreen("plan");message();}
  if(b.dataset.action==="scan")action(async()=>{await mutate("/api/scan",{});render();const heading=view.querySelector("#gap-card");focusHeading(heading);heading.scrollIntoView({block:"start"});message("목록 검사를 완료했어요.");},"여행 조건과 현재 목록을 비교하고 있어요.");
  if(b.dataset.confirm)action(async()=>{await mutate("/api/confirm",{item:b.dataset.confirm});render();message("체크리스트에 추가했어요.");},"후보를 저장하고 있어요.");
});
function queuePacked(id,quantity){
  if(!current||busy)return;
  const saved=current.items.find(i=>i.id===id);
  if(!saved)return;
  if(!packingJob&&quantity===saved.packed){
    const resolved=failed.delete(id);
    drafts.delete(id);
    if(resolved){render();filterValues();message(failed.size?"일부 수량을 저장하지 못했어요.":"현재 수량이 이미 저장되어 있어요.",Boolean(failed.size));}
    return;
  }
  drafts.set(id,String(quantity));
  failed.delete(id);
  if(queued.get(id)===quantity || (!queued.has(id)&&inFlight?.id===id&&inFlight.quantity===quantity))return;
  queued.set(id,quantity);
  message("챙긴 수량을 저장하는 중이에요.",false,true);
  if(!packingJob)packingJob=flushPacked(current.profile.trip_id);
}
async function flushPacked(trip){
  try{
    while(queued.size){
      const [id,quantity]=queued.entries().next().value;
      queued.delete(id);
      inFlight={id,quantity};
      try{
        if(current.items.find(i=>i.id===id)?.packed!==quantity)await mutate("/api/packed",{item:id,quantity});
        if(!queued.has(id)&&drafts.get(id)===String(quantity))drafts.delete(id);
      }catch(error){
        let refreshed=false;
        try{
          saveCurrent((await request("/api/state?id="+encodeURIComponent(trip))).state);
          refreshed=true;
        }catch{}
        failed.set(id,queued.get(id)??quantity);
        for(const [key,desired] of queued)failed.set(key,desired);
        queued.clear();
        const detail=error.status===409&&refreshed?"다른 변경이 먼저 저장되어 최신 목록을 불러왔어요.":error.message;
        message(`수량을 저장하지 못했어요. ${detail} 해당 품목에서 ‘다시 저장’을 눌러주세요.`,true);
        return;
      }finally{
        inFlight=null;
      }
    }
    message(failed.size?"일부 수량을 저장하지 못했어요.":"챙긴 수량을 저장했어요.",Boolean(failed.size));
  }finally{
    packingJob=null;
    render();filterValues();
  }
}
function savePackedInput(input){
  if(!input.reportValidity())return;
  queuePacked(input.dataset.packedInput,input.valueAsNumber);
}
document.addEventListener("input",e=>{
  if(e.target.form?.id==="turn")turnDraft=e.target.value;
  if(e.target.dataset.packedInput)drafts.set(e.target.dataset.packedInput,e.target.value);
});
document.addEventListener("keydown",e=>{
  if(e.key==="Enter"&&e.target.dataset.packedInput&&!busy){
    e.preventDefault();
    savePackedInput(e.target);
  }
});
document.addEventListener("change",e=>{
  const el=e.target;
  if(el.dataset.filter){filter[el.dataset.filter]=el.value;document.querySelector("#items").innerHTML=lists();}
  if(el.dataset.packedInput&&!busy)savePackedInput(el);
  if(el.dataset.check&&!busy)queuePacked(el.dataset.check,el.checked?Math.max(1,Number(drafts.get(el.dataset.check)??current.items.find(i=>i.id===el.dataset.check).packed)||0):0);
});
document.addEventListener("submit",e=>{
  e.preventDefault();
  if(e.target.id==="travel"){
    let p;
    const error=e.target.querySelector("#travel-error");
    error.hidden=true;
    try{p=profile(e.target);}catch(err){error.textContent=err.message;error.hidden=false;message(err.message,true);return;}
    action(async()=>{
      const res=await mutate(editMode?"/api/edit":"/api/new",{profile:p});
      saved=(await request("/api/trips")).trips;
      filter={category:"",priority:"",check:"",source:""};lastQuestion="";setScreen("list");planDraft={};
      const fallback=res.state.recommendation_status==="fallback";
      message(fallback?"Gemma 추천 미완료 · Python 기본 목록을 저장했어요.":"Gemma 추천 결과와 체크리스트를 저장했어요.",fallback);
    },rulesServer?"기본 목록을 만드는 중이에요.":"여행 조건을 바탕으로 가이드를 검색하고 준비물을 추천하는 중이에요.");
  }else if(e.target.id==="turn"){
    const text=new FormData(e.target).get("text").trim();
    action(async()=>{
      const result=await mutate("/api/turn",{text,clarification:lastQuestion});
      lastQuestion=result.status==="held"?result.question:"";
      if(!lastQuestion)turnDraft="";
      render();message(displayModelText(lastQuestion)||(result.status==="applied"?"여행 조건을 변경하고 챙긴 수량을 유지했어요.":"이미 같은 조건이에요."),!!lastQuestion);
    },"수정 요청을 해석하고 추천을 다시 계산하고 있어요.");
  }
});
(async()=>{
  try{
    saved=(await request("/api/trips")).trips;
    const id=getId();
    if(id&&saved.find(t=>t.trip_id===id)){saveCurrent((await request("/api/state?id="+encodeURIComponent(id))).state);screen="list";}
    render();filterValues();
  }catch(e){message(e.message,true);render();}
})();


