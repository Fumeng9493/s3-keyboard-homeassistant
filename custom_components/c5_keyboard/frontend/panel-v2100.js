// Admin configuration UI. Reuses HA's authenticated options flows and validators.
class S3KeyboardSettings extends HTMLElement {
  constructor() { super(); this.attachShadow({mode:"open"}); this.busy=false; this.flow=null; }
  set hass(value) { this._hass=value; this.refreshReadings?.(); if(this.isConnected&&!this.started) this.start(); }
  disconnectedCallback(){this.bundle=null;this.shadowRoot.replaceChildren();this.started=false;this.selected="";}
  connectedCallback() { if(this._hass&&!this.started) this.start(); }
  node(tag,text,parent,cls) { const n=document.createElement(tag); if(text!==undefined)n.textContent=text; if(cls)n.className=cls; parent.append(n); return n; }
  button(text,parent,action) { const b=this.node("button",text,parent); b.type="button"; b.disabled=this.busy; b.addEventListener("click",action); return b; }
  async start() {
    this.started=true; this.busy=true; this.render();
    try { const r=await fetch("/c5-keyboard-assets/strings.json?v=2100"); if(!r.ok)throw Error("无法读取界面文字"); this.words=await r.json(); await this.loadSettings(); }
    catch(e){this.error=e.message;this.busy=false;this.render();}
  }
  async loadSettings() {
    const entries = await this._hass.callApi("GET", "c5_keyboard");
    this.entryId = entries[0]?.panel_id;
    this.flow = null;
    if (this.entryId && this._hass.user.is_admin) {
      this.flow = await this._hass.callApi("POST", "config/config_entries/options/flow", {handler:this.entryId});
    }
    this.busy = false;
    this.render();
  }
  async choose(key,sn) {
    if(this.dirty&&!confirm("切换键盘将放弃未保存的修改，继续吗？")){this.render();return;}
    this.bundle=null;
    await this.submit({next_step_id:key});
    if(!this.error && this.flow?.step_id==="devices"){this.dirty=false;this.render();}
  }
  async secureLink(action,serial) {
    if(!/^DialtaroKeyX1-[0-9A-F]{12}$/.test(serial)){this.error="请输入完整键盘序列号";this.render();return;}
    if(this.dirty){this.error="请先保存未提交的更改";this.render();return;}
    const exists=this.links.includes(serial);
    if(action==="revoke"&&!exists)return;
    if(exists&&!confirm(serial+"\n"+(action==="revoke"?"停用后此键盘将无法控制设备，确认停用？":"旧密钥将失效，需重新写入键盘。确认更换？")))return;
    this.bundle=null;
    await this.perform(async()=>{
      const api="dialtarokeyx1/"+encodeURIComponent(this.entryId)+"/links";
      const r=await this._hass.callApi("POST",api,{serial,action,expected:exists});
      this.notice=r.revoked?"已停用 "+serial:"密钥已生成";
      this.bundle=r.bundle;this.bundleSerial=serial;
      if(r.revoked)this.selected="";
      if(!exists||r.revoked){
        await this._hass.callApi("DELETE","config/config_entries/options/flow/"+encodeURIComponent(this.flow.flow_id));
        this.flow=await this._hass.callApi("POST","config/config_entries/options/flow",{handler:this.entryId});
        this.selected="";
        if(!r.revoked){
          const options=this.flow.description_placeholders||this.flow.menu_options||{};
          const key=Object.keys(options).find(k=>k.startsWith("keyboard_")&&options[k]===serial);
          if(key){
            this.flow=await this._hass.callApi("POST","config/config_entries/options/flow/"+encodeURIComponent(this.flow.flow_id),{next_step_id:key});
            this.selected=serial;
          }
        }
      }
    });
  }
  dashboard(main) {
    const labels=this.flow.description_placeholders||{};
    this.selected=labels.selected_serial||"";
    const opts=Array.isArray(this.flow.menu_options)?Object.fromEntries(this.flow.menu_options.map(k=>[k,labels[k]||k])):this.flow.menu_options||{};
    const ids=Array.isArray(opts)?opts:Object.keys(opts);
    const choices=ids.filter(k=>k.startsWith("keyboard_"));
    this.links=choices.filter(k=>k!=="keyboard_0").map(k=>opts[k]);
    const slots=ids.filter(k=>k.startsWith("slot_"));
    const hero=this.node("section",undefined,main,"hero");
    const logo=this.node("img",undefined,hero);
    logo.alt="";logo.width=50;logo.height=50;logo.onerror=()=>logo.remove();
    logo.src="/c5-keyboard-brand/icon.png";
    this.node("strong","DialtaroKeyX1",hero);
    this.node("span",this.links.length+" 台键盘"+(this.selected?"　 ·　 "+slots.length+" / 6 个按键":""),hero);
    const card=this.node("section",undefined,main,"pair");
    this.node("h3","键盘与通信密钥",card);
    if(choices.length){
      const picker=this.node("select",undefined,card);picker.disabled=this.busy;picker.setAttribute("aria-label","键盘序列号");
      for(const k of choices){const sn=k==="keyboard_0"?"":opts[k];const o=this.node("option",sn||"默认布局",picker);o.value=k;o.selected=sn===(this.selected||"");}
      picker.onchange=()=>this.choose(picker.value,picker.value==="keyboard_0"?"":opts[picker.value]);
    }
    const row=this.node("div",undefined,card,"tools");
    const input=this.node("input",undefined,row);
    input.placeholder="DialtaroKeyX1-XXXXXXXXXXXX";
    input.value=this.selected;input.autocomplete="off";input.disabled=this.busy;
    input.setAttribute("aria-label","键盘完整序列号");
    const serial=()=>input.value.trim();
    this.button("新建/更新密钥",row,()=>this.secureLink("create",serial())).className="primary";
    const revoke=this.button("停用密钥",row,()=>this.secureLink("revoke",serial()));
    revoke.className="danger";
    const updateRevoke=()=>{revoke.disabled=this.busy||!this.links.includes(serial());};
    input.addEventListener("input",updateRevoke);updateRevoke();
    if(this.bundle){
      this.node("h4",this.bundleSerial,card);
      const t=this.node("textarea",undefined,card);t.readOnly=true;t.value=this.bundle;t.onclick=()=>t.select();
      const actions=this.node("div",undefined,card,"tools");
      const copy=this.button("复制密钥",actions,async()=>{try{await navigator.clipboard.writeText(t.value);copy.textContent="已复制";}catch{t.select();copy.textContent="已选中";}});
      this.button("隐藏",actions,()=>{this.bundle=null;this.render();});
    }
    if(!this.selected)return;
    this.node("h3",this.selected,main);
    const grid=this.node("section",undefined,main,"slots");
    for(const k of slots){
      const tile=this.button("",grid,()=>this.submit({next_step_id:k}));
      this.node("span",k.slice(5).padStart(2,"0"),tile);
      this.node("strong",String(opts[k]).replace(/^按键\s*\d+\s*·\s*/,""),tile);
      this.node("i","›",tile);
    }
    if(ids.includes("add"))this.button("＋ 添加设备",grid,()=>this.submit({next_step_id:"add"})).className="add";
    if(this.dirty&&ids.includes("finish"))this.button("保存未提交的更改",main,()=>this.submit({next_step_id:"finish"})).className="save";
  }
  async perform(fn) {
    if(this.busy)return;
    for(const [field,input] of this.inputs||[])field.description={...(field.description||{}),suggested_value:input.type==="checkbox"?input.checked:input.resolve?input.resolve():input.value};
    this.busy=true;this.error="";this.render();
    try { await fn(); }
    catch(e){this.error=e.message||"操作失败，请检查 HA 日志或网络";}
    finally{this.busy=false;this.render();}
  }
  async submit(data) {
    this.notice="";
    this.bundle=null;
    for(const f of this.flow?.data_schema||[])if(Object.hasOwn(data,f.name))f.description={...(f.description||{}),suggested_value:data[f.name]};
    await this.perform(async()=>{
      const next=await this._hass.callApi("POST","config/config_entries/options/flow/"+encodeURIComponent(this.flow.flow_id),data);
      if(next.type==="create_entry") {this.selected="";this.dirty=false;this.flow=await this._hass.callApi("POST","config/config_entries/options/flow",{handler:this.entryId});this.notice="设置已保存";}
      else if(next.type==="abort") {this.flow=null;await this.loadSettings();this.notice="配置已结束";}
      else {this.flow=next;if(next.saved&&!Object.keys(next.errors||{}).length){this.dirty=false;this.notice="设置已保存";}else if(data._save_stay)this.dirty=true;}
    });
  }
  async discard() {
    this.bundle=null;if(this.flow&&this.dirty&&!confirm("关闭会放弃本次尚未保存的配置，确定关闭？"))return false;
    if(this.flow)await this._hass.callApi("DELETE","config/config_entries/options/flow/"+encodeURIComponent(this.flow.flow_id));
    this.flow=null;return true;
  }
  async back() {
    if(!this.flow){history.pushState(null,"","/config/integrations/integration/c5_keyboard");window.dispatchEvent(new Event("location-changed"));return;}
    if (this.flow.step_id === "devices") {
      await this.perform(async () => {
        if (await this.discard()) await this.back();
      });
      return;
    }
    await this.submit(this.flow.type==="menu"?{next_step_id:"devices"}:{_nav:"back"});
  }
  stepWords() { return this.words?.options?.step?.[this.flow?.step_id]||this.words?.config?.step?.[this.flow?.step_id]||{}; }
  label(value) { return ({cool:"制冷",heat:"制热",dry:"除湿",fan_only:"送风",heat_cool:"自动冷暖",auto:"自动",low:"低速",medium:"中速",high:"高速",quiet:"静音",silent:"静音",turbo:"强劲",on:"开启",off:"关闭"})[value]||value; }
  entityName(entity,state) {
    if(typeof this._hass.formatEntityStateName==="function") {try {const name=this._hass.formatEntityStateName(state);if(name&&name!==entity)return name;} catch(e) {}}
    return state.attributes?.friendly_name||this._hass.entities?.[entity]?.name||"未命名设备";
  }
  format(text) { return (text||"").replace(/\{(\w+)\}/g,(_,k)=>this.flow?.description_placeholders?.[k]||""); }
  feedbackPanel(parent) {
    const raw=this.flow.description_placeholders?.preview;
    if(!raw)return;
    const panel=this.node("section",undefined,parent,"pair snapshot");
    this.node("h3","反馈检查",panel);
    const controls=JSON.parse(raw);
    if(!controls.length)this.node("div","设备不可用",panel);
    for(const c of controls){
      const line=this.node("div",undefined,panel,"reading");
      this.node("strong",c.label,line);
      this.node("span",this.formatValue(c.value,c.unit),line);
      this.node("span",c.source_entity||"未读到反馈",line,"source");
    }
  }
  formatValue(v,unit=""){
    if(v==null||v==="unknown"||v==="unavailable"||v==="")return "—";
    if(typeof v==="boolean")return v?"开启":"关闭";
    return String(this.label(v))+(unit&&Number.isFinite(Number(v))?" "+unit:"");
  }
  property(name) {
    if(!/^[\p{L}\d_][\p{L}\d_.-]{0,95}$/u.test(name)||name.includes("..")||
       /token|secret|password|credential|api[_-]?key|auth|private|identity|serial|address|location|密钥|密码/i.test(name))return "";
    return name.split(".").pop().replace(/([a-z])([A-Z])/g,"$1_$2").toLowerCase().replaceAll("-","_").replace(/_\d+_\d+$/,"");
  }
  attributes(state,role){
    const keys=role==="feedback"?Object.values(this.properties).flat():this.properties[role]||[];
    return Object.entries(state?.attributes||{}).filter(([k,v])=>keys.includes(this.property(k))&&
      (typeof v==="boolean"||Number.isFinite(v)||typeof v==="string"&&v.length>0&&v.length<=64&&!/[:][/][/]|[\\/@]|[a-zA-Z0-9_-]{32,}|[\x00-\x1f]/.test(v)));
  }
  entityIndex(){
    const {states={},entities={},devices={},areas={}}=this._hass, counts=new Map();
    this.records=new Map();
    for(const [id,state] of Object.entries(states)){
      const reg=entities[id]||{},deviceId=reg.device_id,dev=devices[deviceId]||{};
      const group=dev.name_by_user||dev.name||"",area=areas[reg.area_id||dev.area_id]?.name||"";
      const name=this.entityName(id,state);
      counts.set(name,(counts.get(name)||0)+1);
      this.records.set(id,{id,domain:id.split(".")[0],name,group,area,deviceId,
        search:[area,group,name,reg.original_name,state.attributes?.friendly_name,id].join(" ").toLowerCase()});
    }
    this.byLabel=new Map();
    for(const r of this.records.values()){
      r.label=counts.get(r.name)>1?r.name+"（"+r.id+"）":r.name;
      this.byLabel.set(r.label,r.id);
    }
  }
  // Higher ranks require positive evidence. Ambiguous names remain manual.
  score(field,r){
    const {id,domain,name}=r,state=this._hass.states[id],a=state?.attributes||{};
    if(!state)return -1;
    if(field==="entity"&&["add","edit_device"].includes(this.flow.step_id)){
      const icon=this.field("icon")?.value;
      const preferred={climate:["climate"],light:["light"],media_player:["media_player"],tv:["media_player"],
        fan:["fan"],cover:["cover"],switch:["switch","input_boolean"],socket:["switch"],lock:["lock"],
        vacuum:["vacuum"],humidity:["humidifier"],temperature:["sensor","number","input_number","water_heater"]}[icon];
      if(preferred&&!preferred.includes(domain))return -1;
      if(icon==="temperature"&&domain==="sensor"&&a.device_class&&a.device_class!=="temperature")return -1;
      if(icon==="tv"&&a.device_class==="tv"||icon==="socket"&&a.device_class==="outlet")return 5;
      return 2;
    }
    if(field==="state_entity"){
      if(domain===this.flow.description_placeholders?.kind)return 5;
      const roles=this.flow.description_placeholders?.kind==="light"?["brightness","color_temperature"]:["temperature","mode","fan"];
      return roles.some(k=>this.attributes(state,k).some(([key])=>!["温度","temperature","percentage"].includes(this.property(key))))?4:0;
    }
    const m=field.match(/^(power|mode|fan|temperature|brightness|color_temperature)_(state|select|value|up|down|on|off)$/);
    if(!m)return 0;
    const [,role,part]=m,act=["up","down","on","off"].includes(part);
    if(act&&domain==="remote")return 1;
    if(part==="state"&&this.attributes(state,role).length)return 4;
    if(domain==="climate")return role==="fan"&&a.fan_mode==null&&!a.fan_modes?.length?-1:2;
    if(domain==="fan")return role==="fan"?4:-1;
    if(domain==="light")return 2;
    if(domain==="remote")return -1;
    const text=[name,a.friendly_name,id].join(" ").toLowerCase();
    const opts=Array.isArray(a.options)?a.options.join(" ").toLowerCase():"";
    const unit=a.unit_of_measurement||"";
    const hvac=/制冷|制热|除湿|(?:^|\s)(cool|heat|dry|fan_only|heat_cool)(?:$|\s)/.test(opts);
    const speeds=/低速|高速|低风|高风|微风|静音|强劲|(?:^|\s)(low|medium|high|turbo|quiet)(?:$|\s)/.test(opts);
    let type="";
    if(/色温|color[_ -]?temp|kelvin/.test(text)||unit==="K")type="color_temperature";
    else if(/室温|室外温度|室内温度|当前温度|环境温度|(?:ambient|room|current|indoor|outdoor)[_. -]*temp/.test(text))type="ambient";
    else if(/扫风|摆风|风向|swing|湿度|humidity|电量|battery|耗电|功率|energy/.test(text)||["humidity","power","energy","battery"].includes(a.device_class))type="other";
    else if(hvac&&!speeds)type="mode";
    else if(speeds||/风速|风量|风力|风档|风挡|风扇模式|fan[_ .-]?(mode|speed|level|rate)|wind[_ .-]?(speed|level)|feng_?su/.test(text))type="fan";
    else if(/亮度|brightness|dimmer|liang_?du/.test(text))type="brightness";
    else if(/温度|设温|升温|降温|温控|temperature|setpoint|wen_?du|(?:^|[_. -])temp\b|_temp_/.test(text)||a.device_class==="temperature"||/°[CF]|℃|℉/.test(unit))type="temperature";
    else if(/模式|制冷|制热|除湿|(?:^|[._ -])(?:mode|hvac|mo_?shi)(?:$|[._ -])/.test(text))type="mode";
    else if(/开机|关机|电源|开关|(?:^|[._ -])(?:on|off|power|switch)(?:$|[._ -])/.test(text))type="power";
    if(type&&type!==role)return -1;
    if(role==="temperature"&&part==="value"&&a.options?.length&&!a.options.some?.(v=>/^[-+]?\d+(?:[.,]\d+)?\s*(?:°[CF]?|℃|℉|度)?$/i.test(String(v))))return -1;
    if(act){
      const up=/开机|开启|增加|上调|升温|加大|下一项|[+＋]|(?:^|[._ -])(?:up|on|plus|increase|next)(?:$|[._ -])/.test(text);
      const down=/关机|关闭|减小|减少|下降|下调|降温|上一项|[－−]|-(?:\s|$)|(?:^|[._ -])(?:down|off|minus|decrease|prev|previous)(?:$|[._ -])/.test(text);
      if(up!==down&&up!==["up","on"].includes(part))return -1;
      return type&&up!==down?5:type?2:0;
    }
    if(!type)return 0;
    if(role==="temperature"&&domain==="sensor"&&!/设定|设置|目标|target|setpoint|set_temp/.test(text))return 1;
    return 5;
  }
  field(name){return this.inputs.find(([f])=>f.name===name)?.[1];}
  stateText(id,field){
    const state=this._hass.states?.[id],a=state?.attributes||{};
    if(!state||state.state==="unavailable")return "不可用";
    if(/^(button|input_button|scene|script)\./.test(id))return "";
    if(field.startsWith("temperature_")){
      const target=this.temperatureReading(id);
      if(target!=="—"||/^(number|input_number|select|input_select)\./.test(id))return target;
      const attrs=this.attributes(state,"temperature").filter(([k])=>!["temperature","温度"].includes(this.property(k)));
      return attrs.length===1?this.formatValue(attrs[0][1]):"—";
    }
    if(field.endsWith("_state")&&["remote","sensor"].includes(id.split(".")[0])){
      const attrs=this.attributes(state,field.slice(0,-6));
      if(attrs.length===1)return this.formatValue(attrs[0][1]);
      if(attrs.length>1)return "";
    }
    if(field==="fan_state"&&id.startsWith("climate."))return this.formatValue(a.fan_mode);
    if(field==="fan_state"&&id.startsWith("fan."))return this.formatValue(a.percentage??a.preset_mode,a.percentage!=null?"%":"");
    if(field==="brightness_state"&&id.startsWith("light."))return this.formatValue(a.brightness==null?null:Math.round(a.brightness*100/255),"%");
    if(field==="color_temperature_state"&&id.startsWith("light."))return this.formatValue(a.color_temp_kelvin,"K");
    if(id.startsWith("remote."))return "";
    if(id.startsWith("climate.")&&["state_entity","entity"].includes(field)){
      return [this.formatValue(state.state),this.temperatureReading(id),this.formatValue(a.fan_mode)].filter(x=>x!=="—").join(" · ");
    }
    return this.formatValue(state.state,a.unit_of_measurement);
  }
  candidates(input,query="",all=false){
    const words=query.trim().toLowerCase().split(/\s+/).filter(Boolean),result=[];
    for(const r of this.records.values()){
      if(input.domains.length&&!input.domains.includes(r.domain))continue;
      if(!all&&this.scope&&r.deviceId!==this.scope)continue;
      if(!words.every(w=>r.search.includes(w)))continue;
      const rank=this.score(input.field,r);
      if(!all&&rank<0)continue;
      result.push({r,rank,available:this._hass.states[r.id]?.state!=="unavailable"});
    }
    return result.sort((a,b)=>Number(b.available)-Number(a.available)||b.rank-a.rank||a.r.name.localeCompare(b.r.name,"zh"));
  }
  picker(input,field,row,current,readings){
    const spec=field.selector.entity,filter=spec.filter;
    input.domains=[spec.domain,...(Array.isArray(filter)?filter:[filter]).map(f=>f?.domain)].flat().filter(Boolean);
    input.field=field.name;
    input.placeholder="搜索房间、设备、功能或实体 ID";input.autocomplete="off";
    input.entityLabel=this.records.get(current)?.label;
    input.resolve=()=>this.byLabel.get(input.value)||input.value.trim();
    const id="entities-"+field.name;
    input.id="pick-"+field.name;
    input.setAttribute("role","combobox");input.setAttribute("aria-controls",id);
    input.setAttribute("aria-expanded","false");input.setAttribute("aria-autocomplete","list");
    row.className="row entity-row";
    const label=row.querySelector("label"),title=label.textContent;
    label.htmlFor=input.id;
    const clear=this.button("清空",row,()=>{input.pick("");input.focus()});
    clear.className="clear-entity";clear.setAttribute("aria-label","清空"+title);
    const list=this.node("div",undefined,row,"results");
    list.id=id;list.setAttribute("role","listbox");list.hidden=true;
    let active=-1,rows=[],all=false,limit=36;
    const close=()=>{list.hidden=true;input.setAttribute("aria-expanded","false");input.removeAttribute("aria-activedescendant");};
    const refresh=()=>{
      const value=input.resolve(),text=value&&this.records.has(value)?this.stateText(value,field.name):"";
      const caption=title+(text?" · "+text:"");
      if(label.textContent!==caption)label.textContent=caption;
      if(input.title!==value)input.title=value;
      clear.disabled=this.busy||!input.value;
    };
    readings.push(refresh);
    input.pick=value=>{
      input.value=this.records.get(value)?.label||value;
      input.dispatchEvent(new Event("change",{bubbles:true}));
      close();
    };
    const draw=()=>{
      list.replaceChildren();list.hidden=false;input.setAttribute("aria-expanded","true");
      const query=this.records.has(input.resolve())?"":input.value;
      const options=this.candidates(input,query,all);
      active=-1;rows=[];input.removeAttribute("aria-activedescendant");
      for(const {r} of options.slice(0,limit)){
        const b=this.button("",list,()=>input.pick(r.id));b.tabIndex=-1;
        b.setAttribute("role","option");b.id=id+"-"+rows.length;
        b.setAttribute("aria-selected",String(r.id===input.resolve()));
        const reading=this.stateText(r.id,field.name);
        this.node("strong",r.name+(reading?" · "+reading:""),b);
        this.node("span",[r.area,r.group,r.id].filter(Boolean).join(" · "),b);
        rows.push(b);
      }
      if(!rows.length)this.node("div","未找到匹配实体",list,"empty");
      if(options.length>limit)this.button("显示更多",list,()=>{limit+=36;draw()});
      this.button(all?"只看推荐":"全部可选实体",list,()=>{all=!all;limit=36;draw()});
    };
    list.addEventListener("mousedown",e=>e.preventDefault());
    input.addEventListener("focus",()=>{all=false;limit=36;input.select();draw()});
    input.addEventListener("click",()=>{if(list.hidden)draw()});
    input.addEventListener("blur",close);
    input.addEventListener("input",()=>{input.setCustomValidity("");limit=36;refresh();draw()});
    input.addEventListener("change",()=>{input.setCustomValidity("");refresh()});
    input.addEventListener("keydown",e=>{
      if(e.isComposing)return;
      if(e.key==="Escape"){e.preventDefault();close();return;}
      if(e.key==="Enter"&&!list.hidden){
        e.preventDefault();if(active>=0)rows[active].click();else if(rows.length===1)rows[0].click();else close();
        return;
      }
      if(e.key!=="ArrowDown"&&e.key!=="ArrowUp")return;
      e.preventDefault();
      if(list.hidden)draw();
      if(!rows.length)return;
      active=active<0?(e.key==="ArrowDown"?0:rows.length-1):(active+(e.key==="ArrowDown"?1:-1)+rows.length)%rows.length;
      rows.forEach((r,i)=>r.classList.toggle("current",i===active));
      input.setAttribute("aria-activedescendant",rows[active].id);
      rows[active].scrollIntoView?.({block:"nearest"});
    });
  }
  configureScope(form,step){
    const devices=new Map();
    for(const r of this.records.values()){
      if(!r.deviceId||!this.inputs.some(([,i])=>i.resolve&&i.domains.includes(r.domain)))continue;
      const label=[r.area,r.group||r.name].filter(Boolean).join(" · ");
      if(!devices.has(r.deviceId))devices.set(r.deviceId,label);
    }
    if(!devices.size)return;
    const bar=this.node("div",undefined,form,"tools scope");
    form.prepend(bar);
    const select=this.node("select",undefined,bar);
    select.disabled=this.busy;select.setAttribute("aria-label","按设备筛选");
    this.node("option","全部设备",select).value="";
    const labels=new Map();
    for(const [id,title] of [...devices].sort((a,b)=>a[1].localeCompare(b[1],"zh"))){
      const n=(labels.get(title)||0)+1;labels.set(title,n);
      const label=n===1?title:title+" ("+n+")";
      this.node("option",label,select).value=id;
    }
    if(!devices.has(this.scope))this.scope="";
    select.value=this.scope;
    let fill;
    select.addEventListener("change",()=>{this.scope=select.value;if(fill)fill.disabled=!this.scope});
    if(step!=="mapping")return;
    fill=this.button("匹配空白项",bar,()=>{
      if(!this.scope)return;
      let count=0;
      for(const [f,i] of this.inputs){
        if(!i.resolve||i.value||i.disabled||/_(on|off|up|down)$/.test(f.name))continue;
        const candidates=this.candidates(i).filter(x=>x.available&&x.rank>=4);
        if(candidates.length!==1)continue;
        const target=candidates[0].r.id;
        if(f.name.endsWith("_state")){
          const role=f.name.slice(0,-6);
          if(["state_entity",role+"_value",role+"_select"].some(key=>this.field(key)?.resolve()===target))continue;
          if(this.field(role+"_attribute")?.value)continue;
        }
        i.pick(target);count++;
      }
      result.textContent=count?"已匹配 "+count+" 项，尚未保存":"没有唯一匹配的空白项";
    });
    fill.disabled=this.busy||!this.scope;
    const result=this.node("span","",bar);
    result.setAttribute("role","status");
  }
  syncAttributes(role){
    const select=this.field(role+"_attribute");
    if(!select)return;
    const source=this.field(role==="feedback"?"feedback":role+"_state")?.resolve()||this.field("state_entity")?.resolve()||"";
    const state=this._hass.states?.[source];
    const attrs=this.attributes(state,role);
    const previous=select.source===undefined?select.initial:select.value;
    const changed=select.source!==undefined&&select.source!==source;
    const signature=JSON.stringify([source,attrs]);
    if(select.signature===signature)return;
    select.signature=signature;select.source=source;
    select.replaceChildren();
    this.node("option","自动读取",select).value="";
    for(const [key,v] of attrs)this.node("option",key+" · "+this.formatValue(v),select).value=key;
    if(previous&&!changed&&!attrs.some(([k])=>k===previous)){
      this.node("option",previous+"（暂不可用）",select).value=previous;
    }
    select.value=changed?"":previous||"";
    select.parentElement.hidden=!source||(!attrs.length&&!select.value);
  }
  arrange(form,step){
    if(["mapping","control","media","add","edit_device"].includes(step))this.configureScope(form,step);
    if(step==="mapping"){
      const groups=[["power","电源"],["mode","运行模式"],["fan","风速"],["temperature","设定温度"],["brightness","亮度"],["color_temperature","色温"]];
      for(const [role,title] of groups){
        const fields=this.inputs.filter(([f])=>f.name.startsWith(role+"_"));
        if(!fields.length)continue;
        const block=this.node("section",undefined,form,"group");
        this.node("h3",title,block);
        const main=this.node("div",undefined,block,"columns");
        const actions=role==="power"?main:this.node("details",undefined,block);
        if(actions!==main){
          this.node("summary","方向按钮 / 遥控指令",actions);
          if(fields.some(([f,i])=>/_(up|down)$/.test(f.name)&&i.value))actions.open=true;
        }
        const extra=actions===main?main:this.node("div",undefined,actions,"columns");
        for(const [f,input] of fields){
          const target=/_(up|down|on|off)(_command)?$/.test(f.name)?extra:main;
          target.append(input.parentElement);
        }
      }
      for(const key of ["remote_device","pulse_interval"]){
        const input=this.field(key);if(input)form.append(input.parentElement);
      }
    }
    if(step==="control"||step==="feature"){
      const {index,count}=this.flow.description_placeholders||{};
      if(index&&count)form.prepend(this.node("h3","控制项 "+index+" / "+count,form));
    }
    if(step==="remote"){
      for(const role of ["mode","fan"]){
        const order=this.field(role+"_choices"),initial=this.field("initial_"+role);
        if(!order||!initial)continue;
        const change=()=>{
          const current=initial.value;
          initial.replaceChildren();
          const values=order.value.split(",").filter(Boolean);
          for(const v of values)this.node("option",this.label(v),initial).value=v;
          if(values.includes(current))initial.value=current;
          initial.required=true;
        };
        order.addEventListener("change",change);change();
      }
    }
  }
  conditionalFields(step){
    const show=(input,visible,required=false)=>{
      if(!input)return;
      input.parentElement.hidden=!visible;
      input.disabled=this.busy||!visible;
      input.required=visible&&required;
    };
    if(step==="mapping"){
      let any=false;
      for(const [f,i] of this.inputs){
        if(!f.name.endsWith("_command"))continue;
        const active=this.field(f.name.slice(0,-8))?.resolve()?.startsWith("remote.");
        show(i,active,!!active);
        if(active)any=true;
      }
      show(this.field("remote_device"),any);
      for(const role of Object.keys(this.properties))if(role!=="feedback")this.syncAttributes(role);
    }else if(step==="control"){
      const mode=this.field("mode")?.value;
      show(this.field("entity"),mode==="entity",true);
      for(const name of ["up","down"])show(this.field(name),mode==="buttons");
      for(const name of ["remote","remote_device","up_command","down_command"])show(this.field(name),mode==="remote",name==="remote");
      for(const name of ["up_label","down_label"])show(this.field(name),mode==="remote"||mode==="buttons");
      show(this.field("feedback"),mode!=="entity",mode==="readonly");
      this.syncAttributes("feedback");
      const attr=this.field("feedback_attribute");
      if(attr){
        const visible=mode!=="entity"&&!!attr.source&&!!(attr.value||attr.options.length>1);
        show(attr,visible);
      }
    }
  }
  temperatureReading(id) {
    const state=this._hass.states?.[id];
    if(!state||state.state==="unavailable")return "—";
    const a=state.attributes||{},target=a.target_temperature??a.target_temp??a.set_temperature;
    const room=/室温|环境温度|当前温度|室内温度|室外温度|(?:ambient|room|current|indoor|outdoor)[_ .-]*temp/i.test(id+" "+(a.friendly_name||""));
    const raw=id.startsWith("climate.")?(a.temperature??target):/^(number|input_number|select|input_select)\./.test(id)?state.state:target??(id.startsWith("sensor.")&&!room?state.state:null);
    const match=String(raw).trim().match(/^([+-]?\d+(?:[.,]\d+)?)\s*(°\s*[CF]?|℃|℉|度|摄氏度|[CF])?$/i);
    if(!match)return "—";
    return match[1]+" "+(match[2]||a.unit_of_measurement||this._hass.config?.unit_system?.temperature||"°C");
  }
  render() {
    this.inputs=[];this.refreshReadings=null;
    this.shadowRoot.replaceChildren();
    const style=this.node("style",undefined,this.shadowRoot);
    style.textContent=`:host{display:block;color:var(--primary-text-color,#183048);background:var(--primary-background-color,#f5f7fa);min-height:100vh;font-family:var(--paper-font-body1_-_font-family,system-ui)}*{box-sizing:border-box}header{position:sticky;top:0;z-index:2;display:flex;align-items:center;justify-content:space-between;gap:12px;padding:16px;background:var(--card-background-color,white);border-bottom:1px solid #8884}h2{margin:0;font-size:20px}main{max-width:920px;padding:24px;margin:auto}button{border:1px solid #8885;border-radius:12px;background:var(--card-background-color,white);color:inherit;padding:12px 18px;font:inherit;cursor:pointer}button:hover{border-color:var(--primary-color,#0288d1)}button:disabled{opacity:.5;cursor:default}.choice-row{display:flex;align-items:center;gap:8px;margin:8px 0}.choice-row span{flex:1}.menu{display:block;width:100%;margin:12px 0;text-align:left;min-height:56px}.row{margin:20px 0}label{display:block;font-weight:600;margin-bottom:9px}input,select{font:inherit;background:var(--card-background-color,white);color:inherit;border:1px solid #8887;border-radius:10px;width:100%;padding:12px}input[type=checkbox]{width:24px;height:24px}.error{color:var(--error-color,#d32f2f);white-space:pre-line}.save{background:var(--primary-color,#0288d1);color:white;width:100%;margin:24px 0}form{background:var(--card-background-color,white);border-radius:16px;padding:20px}.status{padding:12px 0;min-height:24px}.entity-row input{width:calc(100% - 90px)}.clear-entity{margin-left:8px;min-width:76px}.save-top{background:var(--primary-color,#0288d1);color:white}`;
    style.textContent+='main{max-width:960px;padding:24px 18px 64px}.status:empty{display:none}.hero,.pair,.slots button{border-radius:20px}.hero{padding:26px;color:white;background:linear-gradient(115deg,#15335a,#176785);display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}.hero strong{font-size:25px;letter-spacing:-.6px}.hero span{font-size:14px}.pair,.slots button{background:var(--card-background-color,white);border:1px solid #8598b338;box-shadow:0 4px 16px #19355406}.pair{padding:20px;margin:16px 0 28px}.pair h3{margin:0 0 15px}.tools{display:flex;gap:10px;flex-wrap:wrap;margin-top:14px}.tools:empty{display:none}.tools input{flex:1;min-width:205px}.primary{background:#1266ba;color:white}.danger{color:var(--error-color,#bd3434)}summary{cursor:pointer;color:var(--primary-color,#1266ba);font-weight:600;margin-top:18px}.pair textarea{width:100%;min-height:88px;padding:10px;border-radius:10px;background:var(--primary-background-color);color:inherit}.slots{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}.slots button{display:flex;align-items:center;text-align:left;gap:14px;padding:20px;min-height:90px;overflow-wrap:anywhere}.slots span{background:#268ac81c;color:var(--primary-color,#1266ba);padding:12px;border-radius:13px;font-variant-numeric:tabular-nums}.slots i{margin-left:auto;font-size:25px;opacity:.5}.slots .add{justify-content:center;border:2px dashed #809bb875;color:var(--primary-color,#1266ba)}.slots button:hover{border-color:var(--primary-color,#1266ba)}@media(max-width:640px){.slots{grid-template-columns:1fr}header button{padding:9px}h2{font-size:17px}.hero{padding:20px}.pair{padding:16px}}';
    style.textContent+='.hero img{border-radius:11px;background:white}.hero strong{margin-right:auto}.tools button:disabled{opacity:.45;cursor:default}[hidden]{display:none!important}';

    style.textContent+='.group{border-top:1px solid #8598b34a;margin:18px 0;padding:6px 0 10px}.group h3{margin:16px 0 10px}.columns{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px 20px;align-items:start}.columns .row{margin:6px 0}.columns input,.columns select{min-width:0}.entity-row{position:relative}.entity-row input{width:calc(100% - 80px)}.clear-entity{min-width:0;width:72px;padding:12px 0}.results{position:absolute;z-index:4;top:100%;left:0;right:0;max-height:min(320px,45vh);overflow:auto;overscroll-behavior:contain;padding:6px;border-radius:12px;background:var(--card-background-color,white);border:1px solid #8598b36b;box-shadow:0 8px 28px #12254a27}.results button{display:block;text-align:left;width:100%;border:0;padding:10px;overflow-wrap:anywhere}.results button:hover,.results button.current,.results button[aria-selected=true]{background:#268ac81c}.results span{display:block;color:var(--secondary-text-color,#526578);margin-top:4px}.empty{padding:12px}.scope{margin:0 0 18px;align-items:center}.scope select{flex:1;min-width:170px}.scope span:empty{display:none}.reading{display:grid;grid-template-columns:1fr 1fr 2fr;gap:8px;align-items:center;padding:10px 0;overflow-wrap:anywhere}.reading+.reading{border-top:1px solid #8598b32b}.source{color:var(--secondary-text-color,#526578)}.row:has(input[type=checkbox]){display:flex;gap:12px;align-items:center}.row:has(input[type=checkbox]) label{margin:0}.save{margin:16px 0 0}.check{width:100%;margin-top:10px;color:var(--primary-color,#1266ba)}header{z-index:6}.snapshot{scroll-margin-top:96px}.row label{overflow-wrap:anywhere}@media(max-width:700px){.columns{grid-template-columns:minmax(0,1fr)}.group h3{margin:10px 0}.reading{grid-template-columns:1fr 1fr}.source{grid-column:1/-1}main{padding:14px 10px 42vh}form{padding:16px}header{padding:10px}}';
    const head=this.node("header",undefined,this.shadowRoot);
    const b=this.button("← 返回",head,()=>this.back());b.disabled=this.busy;
    const w=this.stepWords();this.node("h2",this.flow?(w.title||"键盘设置"):"DialtaroKeyX1",head);
    this.button("关闭 ×",head,()=>this.perform(async()=>{if(await this.discard()){history.pushState(null,"","/config/integrations/integration/c5_keyboard");window.dispatchEvent(new Event("location-changed"));}}));
    const main=this.node("main",undefined,this.shadowRoot);

    this.node("div",this.busy?"正在处理…":this.notice||"",main,"status");
    if(this.error)this.node("p",this.error,main,"error");
    if(!this._hass?.user?.is_admin){this.node("p","请使用 HA 管理员账号配置。",main);return;}
    if (!this.flow) {
      if (!this.busy && !this.error) this.node("p","请在“设置 → 设备与服务”中添加或启用 DialtaroKeyX1。",main);
      return;
    }
    if(this.flow.step_id==="devices"){this.scope="";this.dashboard(main);return;}
    const device=this.flow.description_placeholders?.device;
    if(device&&["device","remove"].includes(this.flow.step_id))this.node("h3",device,main);
    this.feedbackPanel(main);
    if(this.flow.description_placeholders?.preview&&!this.busy)main.querySelector(".snapshot")?.scrollIntoView?.({block:"start"});
    const errors=this.flow.errors||{};
    for(const [key,value] of Object.entries(errors))this.node("p",(this.words?.options?.error?.[value]||this.words?.config?.error?.[value]||value),main,"error");
    if(this.flow.type==="menu") {
      const entries=Array.isArray(this.flow.menu_options)?this.flow.menu_options:Object.keys(this.flow.menu_options||{});
      for(const key of entries){if(key==="devices"||key==="back"||key==="return")continue;this.button(key==="finish"?"保存设置":this.format((!Array.isArray(this.flow.menu_options)&&this.flow.menu_options[key])||w.menu_options?.[key]||({edit_device:"设备基本设置",configure:"配置控制项",media:"影音播放动作",remote:"遥控记忆与校准",remove:"删除此设备"})[key]||key),main,()=>this.submit({next_step_id:key})).className="menu";}
      return;
    }
    if(this.flow.type!=="form"){this.node("p","此步骤请使用 HA 原生配置入口完成。",main);return;}
    const form=this.node("form",undefined,main);const inputs=[];this.inputs=inputs;
    const readings=[];
    const step=this.flow.step_id;
    this.properties=JSON.parse(this.flow.description_placeholders?.attributes||"{}");
    if(this.flow.data_schema?.some(f=>f.selector?.entity))this.entityIndex();
    if(["devices","device","add","edit_device"].includes(step))this.scope="";
    for(const field of this.flow.data_schema||[]) {
      if(field.name==="_nav"||field.name==="_save_stay")continue;
      const row=this.node("div",undefined,form,"row");
      this.node("label",({mode_choices:"模式循环顺序",fan_choices:"风速循环顺序"}[field.name]||w.data?.[field.name]||field.name)+(field.required?" *":""),row);
      const selector=field.selector||{};let selection=selector.select;let input;
      const current=field.description?.suggested_value??field.default;
      if(field.name==="initial_mode"||field.name==="initial_fan"){
        const source=(this.flow.data_schema||[]).find(f=>f.name===(field.name==="initial_mode"?"mode_choices":"fan_choices"));
        const csv=source?.description?.suggested_value??source?.default??"";
        selection={options:String(csv).split(",").filter(Boolean).map(value=>({value,label:this.label(value)}))};
      }
      if(field.name==="mode_choices"||field.name==="fan_choices"){
        input=this.node("input",undefined,row);input.type="hidden";input.value=String(current||"");
        const options=field.name==="mode_choices"?["cool","heat","dry","fan_only","auto","heat_cool"]:["auto","low","medium","high","quiet","turbo"];
        let order=input.value.split(",").map(x=>x.trim()).filter(Boolean);
        const box=this.node("div",undefined,row);
        const draw=()=>{box.replaceChildren();order.forEach((v,i)=>{const line=this.node("div",undefined,box,"choice-row");this.node("span",this.label(v),line);const up=this.button("↑",line,()=>{[order[i-1],order[i]]=[order[i],order[i-1]];draw();});up.disabled=this.busy||i===0;const down=this.button("↓",line,()=>{[order[i+1],order[i]]=[order[i],order[i+1]];draw();});down.disabled=this.busy||i===order.length-1;this.button("移除",line,()=>{order.splice(i,1);draw();});});const add=this.node("select",undefined,box);for(const v of options.filter(x=>!order.includes(x))){const o=this.node("option",this.label(v),add);o.value=v;}const b=this.button("添加选项",box,()=>{if(add.value){order.push(add.value);draw();}});b.disabled=this.busy||!options.some(x=>!order.includes(x));if(input.value!==order.join(","))this.dirty=true;input.value=order.join(",");input.dispatchEvent(new Event("change",{bubbles:true}));};draw();
        inputs.push([field,input]);continue;
      }
      if(field.name.endsWith("_attribute")){
        input=this.node("select",undefined,row);
        input.initial=current||"";
      } else if(selection) {
        input=this.node("select",undefined,row);
        if(!field.required&&!["icon","kind","slot","category","mode","feature","role"].includes(field.name)){const o=this.node("option","留空",input);o.value="";}
        for(const item of selection.options||[]) {
          if(field.name==="icon"&&(item.value??item)==="default")continue;
          const o=this.node("option",typeof item==="string"?item:item.label,input);o.value=typeof item==="string"?item:item.value;
        }
      } else {
        input=this.node("input",undefined,row);
        input.type=field.type==="boolean"||selector.boolean?"checkbox":["integer","float","number"].includes(field.type)||selector.number?"number":"text";
        if(input.type==="number"){input.step="any";if(field.valueMin!==undefined)input.min=field.valueMin;if(field.valueMax!==undefined)input.max=field.valueMax;}
        if(selector.entity)this.picker(input,field,row,current,readings);
      }
      const value=field.description?.suggested_value??field.default;
      if(input.type==="checkbox")input.checked=Boolean(value);else if(value!==undefined&&value!==null)input.value=input.entityLabel||String(value);
      if(input.type!=="checkbox")input.required=Boolean(field.required);
      input.addEventListener("input",()=>{this.dirty=true;});input.addEventListener("change",()=>{this.dirty=true;});
      if(this.flow.step_id==="custom"&&field.name==="category"&&this.flow.description_placeholders?.category)row.hidden=true;
      input.disabled=this.busy;inputs.push([field,input]);
    }
    this.arrange(form,step);
    if(readings.length){
      this.refreshReadings=()=>{readings.forEach(refresh=>refresh());this.conditionalFields(step);};
      this.refreshReadings();
    }
    const source=["add","edit_device"].includes(step);
    const field=name=>inputs.find(([f])=>f.name===name)?.[1];
    const kind=field("kind"),icon=field("icon"),entity=field("entity"),mode=field("mode");
    if(step==="mapping"){
      const check=this.button("检查反馈",form,()=>send(false,true));
      check.className="check";
    }
    const submit=this.node("button","",form,"save");submit.type="submit";submit.disabled=this.busy;
    const {index,count}=this.flow.description_placeholders||{};
    const hasNext=()=>source?kind.value==="combined":
      step==="custom"||step==="control"&&mode?.value==="entity"||
      ["control","feature"].includes(step)&&Number(index)<Number(count);
    const update=()=>{
      if(source){
        const label=icon.selectedOptions[0]?.textContent||"设备";
        for(const option of kind.options)option.textContent=(option.value==="standard"?"标准":"组合")+label;
        if(entity){
          const hide=kind.value!=="standard";
          entity.parentElement.hidden=hide;entity.disabled=this.busy||hide;entity.required=!hide;
        }
      }
      submit.textContent=hasNext()?"下一步配置":"保存设置";
    };
    form.addEventListener("input",()=>{const section=main.querySelector(".snapshot");if(section)section.hidden=true});
    for(const [,el] of inputs)el.addEventListener("change",()=>{
      const section=main.querySelector(".snapshot");if(section)section.hidden=true;
      this.conditionalFields(step);update();
    });
    update();
    const send=(stay,preview=false)=>{
      const values={_save_stay:stay};
      if(preview)values._preview=true;
      for(const [f,input] of inputs){
        if(input.disabled||input.parentElement.hidden&&f.name!=="category")continue;
        if(input.resolve){
          const id=input.resolve();
          const valid=!id||this.records.has(id)&&(!input.domains.length||input.domains.includes(id.split(".")[0]))||id===f.description?.suggested_value;
          input.setCustomValidity(valid?"":"请从候选列表选择实体");
          if(id)values[f.name]=id;
        }else if(input.type==="checkbox")values[f.name]=input.checked;
        else if(input.value!==""||(input.type!=="number"&&input.tagName!=="SELECT"))values[f.name]=input.type==="number"?Number(input.value):input.value;
      }
      if(!preview&&form.reportValidity&&!form.reportValidity())return;
      if(preview&&inputs.some(([,el])=>el.resolve&&!el.disabled&&!el.reportValidity()))return;
      if(source&&values.kind!=="standard")delete values.entity;
      this.submit(values);
    };
    form.addEventListener("submit",event=>{event.preventDefault();if(!this.busy)send(!hasNext());});
  }
}
if(!customElements.get("dialtarokeyx1-settings-v2100"))customElements.define("dialtarokeyx1-settings-v2100",S3KeyboardSettings);
