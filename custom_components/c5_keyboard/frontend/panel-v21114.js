// Admin configuration UI. Reuses HA's authenticated options flows and validators.
class S3KeyboardSettings extends HTMLElement {
  constructor() { super(); this.attachShadow({mode:"open"}); this.busy=false; this.flow=null; }
  set hass(value) {
    const old=this._hass;
    this._hass=value;
    if(this.refreshScope&&(!this.records.size||["entities","devices","areas"].some(k=>old?.[k]!==value[k]))){
      // HA may deliver the registries after the form. Keep all unsaved inputs.
      const picks=[...this.inputs.map(([,el])=>el),...(this.editor?.pickers||[]).map(x=>x.el)]
        .filter(el=>el.resolve&&this.records.has(el.resolve())).map(el=>[el,el.resolve()]);
      this.entityIndex();
      for(const [el,id] of picks)el.value=this.records.get(id)?.label||id;
      this.refreshScope();
    }
    this.refreshReadings?.();
    if(this.isConnected&&!this.started)this.start();
  }
  disconnectedCallback(){this.bundle=null;this.shadowRoot.replaceChildren();this.started=false;this.selected="";}
  connectedCallback() { if(this._hass&&!this.started) this.start(); }
  node(tag,text,parent,cls) { const n=document.createElement(tag); if(text!==undefined)n.textContent=text; if(cls)n.className=cls; parent.append(n); return n; }
  button(text,parent,action) { const b=this.node("button",text,parent); b.type="button"; b.disabled=this.busy; b.addEventListener("click",action); return b; }
  async start() {
    this.started=true; this.busy=true; this.render();
    try { const r=await fetch("/c5-keyboard-assets/strings.json?v=21114"); if(!r.ok)throw Error("无法读取界面文字"); this.words=await r.json(); await this.loadSettings(); }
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
    if(ids.includes("add"))this.button("添加设备",grid,()=>this.submit({next_step_id:"add"})).className="add";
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
      else {
        if(next.step_id===this.flow.step_id&&Object.keys(next.errors||{}).length){
          for(const f of next.data_schema||[])if(Object.hasOwn(data,f.name))
            f.description={...(f.description||{}),suggested_value:data[f.name]};
        }
        this.flow=next;
        if(next.step_id==="devices")this.dirty=false;
        else if(data._save_stay)this.dirty=true;
        if(next.saved&&!Object.keys(next.errors||{}).length){this.dirty=false;this.notice="设置已保存";}
      }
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
    const problem=this.flow.description_placeholders.preview_problem;
    if(problem||!controls.length)this.node("div",problem||"暂无控制项",panel);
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
  // Translate directional suffixes only for button captions. Keep raw names for matching.
  buttonCaption(name){
    return name.replace(/(温度|水温|湿度|色温|音量|亮度|风速|风量|风力|速度|档位|挡位|频道|开度|音调|时长|定时|模式)\s*([+＋－−-])\s*$/u,
      (_,role,sign)=>{
        const up=sign==="+"||sign==="＋";
        if(role==="频道")return up?"下一频道":"上一频道";
        if(role==="模式")return up?"下一模式":"上一模式";
        if(/温|湿度|档位|挡位/.test(role))return role+(up?"升高":"降低");
        return role+(up?"增加":"减小");
      });
  }
  entityIndex(){
    const {states={},entities={},devices={},areas={}}=this._hass, counts=new Map();
    this.records=new Map();
    for(const [id,state] of Object.entries(states)){
      const reg=entities[id]||{},deviceId=reg.device_id,dev=devices[deviceId]||{};
      const group=dev.name_by_user||dev.name||"",area=areas[reg.area_id||dev.area_id]?.name||"";
      const name=this.entityName(id,state),domain=id.split(".")[0];
      const caption=domain==="button"||domain==="input_button"?this.buttonCaption(name):name;
      counts.set(caption,(counts.get(caption)||0)+1);
      this.records.set(id,{id,domain,name,caption,group,area,deviceId,
        search:[area,group,name,caption,reg.original_name,state.attributes?.friendly_name,id].join(" ").toLowerCase()});
    }
    this.byLabel=new Map();
    for(const r of this.records.values()){
      r.label=counts.get(r.caption)>1?r.caption+"（"+r.id+"）":r.caption;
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
      const up=/开机|开启|增加|升高|上调|升温|加大|下一(?:项|模式)|[+＋]|(?:^|[._ -])(?:up|on|plus|increase|next)(?:$|[._ -])/.test(text);
      const down=/关机|关闭|减小|减少|降低|下降|下调|降温|上一(?:项|模式)|[－−]|-(?:\s|$)|(?:^|[._ -])(?:down|off|minus|decrease|prev|previous)(?:$|[._ -])/.test(text);
      // Mode commands follow list order. Numeric changes and power keep
      // their increase/decrease and on/off meanings.
      const positive=role==="mode"?part==="down":["up","on"].includes(part);
      if(up!==down&&up!==positive)return -1;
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
      if(this.scope&&r.deviceId!==this.scope)continue;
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
      const caption=title+(text&&text!=="—"?" · "+text:"");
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
        this.node("strong",r.caption+(reading?" · "+reading:""),b);
        this.node("span",[r.area,r.group,r.id].filter(Boolean).join(" · "),b);
        rows.push(b);
      }
      if(!rows.length)this.node("div","未找到匹配实体",list,"empty");
      if(options.length>limit)this.button("显示更多",list,()=>{limit+=36;draw()});
      this.button(all?"只看推荐":this.scope?"此设备全部实体":"全部可选实体",list,()=>{all=!all;limit=36;draw()});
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
  configureScope(form,step,spec){
    const info=this.flow.description_placeholders??={};
    const basic=["add","edit_device"].includes(step);
    const domains=new Set(this.inputs.flatMap(([,i])=>i.domains||[]));
    if(basic||spec){
      for(const d of [...(spec?.domains||[]),...(spec?.actions||[]),"remote"])domains.add(d);
    }
    const bar=this.node("div",undefined,form,"tools scope");
    form.prepend(bar);
    const select=this.node("select",undefined,bar);
    select.disabled=this.busy;select.setAttribute("aria-label","按设备筛选");
    let fill;
    this.refreshScope=()=>{
      const devices=new Map();
      for(const r of this.records.values()){
        if(!r.deviceId||!domains.has(r.domain))continue;
        if(!devices.has(r.deviceId))devices.set(r.deviceId,[r.area,r.group||r.caption].filter(Boolean).join(" · "));
      }
      const ids=JSON.parse(info.scope_entities||"[]");
      const bound=new Set(ids.map(id=>this.records.get(id)?.deviceId));
      this.scope=info.device_scope??(bound.size===1?[...bound][0]||"":"");
      select.replaceChildren();
      this.node("option","全部设备",select).value="";
      const labels=new Map();
      for(const [id,title] of [...devices].sort((a,b)=>a[1].localeCompare(b[1],"zh")||a[0].localeCompare(b[0]))){
        const n=(labels.get(title)||0)+1;labels.set(title,n);
        this.node("option",n===1?title:title+" ("+n+")",select).value=id;
      }
      if(this.scope&&!devices.has(this.scope)){
        const dev=this._hass.devices?.[this.scope];
        this.node("option",(dev?.name_by_user||dev?.name||"已选设备")+"（暂不可用）",select).value=this.scope;
      }
      bar.hidden=!devices.size&&!this.scope;
      select.value=this.scope;
      if(fill)fill.disabled=this.busy||!this.scope;
    };
    this.refreshScope();
    select.addEventListener("change",()=>{
      this.scope=info.device_scope=select.value;
      this.dirty=true;
      if(fill)fill.disabled=!this.scope;
      if(basic&&this.field("kind")?.value==="standard")this.checkSource();
      this.editor?.invalidate();
    });
    if(step!=="mapping")return;
    fill=this.button("匹配空白项",bar,()=>{
      if(!this.scope)return;
      let count=0;
      for(const [f,i] of this.inputs){
        if(!form.contains(i)||!i.resolve||i.value||i.matches(":disabled")||/_(on|off|up|down)$/.test(f.name))continue;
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
  checkSource(){
    const input=this.field("entity"),r=this.records.get(input?.resolve());
    input?.setCustomValidity("");
    if(r&&((this.scope&&r.deviceId!==this.scope)||this.score("entity",r)<0))input.pick("");
  }
  arrange(form,step,spec){
    if(["mapping","standard","custom","control","media","add","edit_device"].includes(step))this.configureScope(form,step,spec);
    if(step==="mapping"){
      const groups=[["power","电源"],["mode","运行模式"],["fan","风速"],["temperature","设定温度"],["brightness","亮度"],["color_temperature","色温"]];
      for(const [role,title] of groups){
        const fields=this.inputs.filter(([f])=>f.name.startsWith(role+"_"));
        if(!fields.length)continue;
        const block=this.node("fieldset",undefined,form,"group function-card");
        this.cardGroups.set(role,block);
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
        const active=!i.closest("fieldset[disabled]")&&this.field(f.name.slice(0,-8))?.resolve()?.startsWith("remote.");
        show(i,active,!!active);
        if(active)any=true;
      }
      show(this.field("remote_device"),any);
      for(const role of Object.keys(this.properties))if(role!=="feedback")this.syncAttributes(role);
    }else if(step==="control"){
      const mode=this.field("mode")?.value;
      show(this.field("entity"),mode==="entity",true);
      for(const side of ["up","down"]){
        const active=mode==="buttons"||mode==="single"&&side==="up";
        const input=this.field(side),remote=active&&input?.resolve()?.startsWith("remote.");
        show(input,active,mode==="single");
        show(this.field(side+"_label"),active);
        show(this.field(side+"_command"),!!remote,true);
        show(this.field(side+"_remote_device"),!!remote);
      }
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
    this.inputs=[];this.refreshReadings=null;this.editor=null;this.refreshScope=null;this.scope="";
    this.cardGroups=new Map();
    this.shadowRoot.replaceChildren();
    const style=this.node("style",undefined,this.shadowRoot);
    style.textContent=`:host{display:block;color:var(--primary-text-color,#183048);background:var(--primary-background-color,#f5f7fa);min-height:100vh;font-family:var(--paper-font-body1_-_font-family,system-ui)}*{box-sizing:border-box}header{position:sticky;top:0;z-index:2;display:flex;align-items:center;justify-content:space-between;gap:12px;padding:16px;background:var(--card-background-color,white);border-bottom:1px solid #8884}h2{margin:0;font-size:20px}main{max-width:920px;padding:24px;margin:auto}button{border:1px solid #8885;border-radius:12px;background:var(--card-background-color,white);color:inherit;padding:12px 18px;font:inherit;cursor:pointer}button:hover{border-color:var(--primary-color,#0288d1)}button:disabled{opacity:.5;cursor:default}.choice-row{display:flex;align-items:center;gap:8px;margin:8px 0}.choice-row span{flex:1}.menu{display:block;width:100%;margin:12px 0;text-align:left;min-height:56px}.row{margin:20px 0}label{display:block;font-weight:600;margin-bottom:9px}input,select{font:inherit;background:var(--card-background-color,white);color:inherit;border:1px solid #8887;border-radius:10px;width:100%;padding:12px}input[type=checkbox]{width:24px;height:24px}.error{color:var(--error-color,#d32f2f);white-space:pre-line}.save{background:var(--primary-color,#0288d1);color:white;width:100%;margin:24px 0}form{background:var(--card-background-color,white);border-radius:16px;padding:20px}.status{padding:12px 0;min-height:24px}.entity-row input{width:calc(100% - 90px)}.clear-entity{margin-left:8px;min-width:76px}.save-top{background:var(--primary-color,#0288d1);color:white}`;
    style.textContent+='main{max-width:960px;padding:24px 18px 64px}.status:empty{display:none}.hero,.pair,.slots button{border-radius:20px}.hero{padding:26px;color:white;background:linear-gradient(115deg,#15335a,#176785);display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}.hero strong{font-size:25px;letter-spacing:-.6px}.hero span{font-size:14px}.pair,.slots button{background:var(--card-background-color,white);border:1px solid #8598b338;box-shadow:0 4px 16px #19355406}.pair{padding:20px;margin:16px 0 28px}.pair h3{margin:0 0 15px}.tools{display:flex;gap:10px;flex-wrap:wrap;margin-top:14px}.tools:empty{display:none}.tools input{flex:1;min-width:205px}.primary{background:#1266ba;color:white}.danger{color:var(--error-color,#bd3434)}summary{cursor:pointer;color:var(--primary-color,#1266ba);font-weight:600;margin-top:18px}.pair textarea{width:100%;min-height:88px;padding:10px;border-radius:10px;background:var(--primary-background-color);color:inherit}.slots{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px}.slots button{display:flex;align-items:center;text-align:left;gap:14px;padding:20px;min-height:90px;overflow-wrap:anywhere}.slots span{background:#268ac81c;color:var(--primary-color,#1266ba);padding:12px;border-radius:13px;font-variant-numeric:tabular-nums}.slots i{margin-left:auto;font-size:25px;opacity:.5}.slots .add{justify-content:center;border:2px dashed #809bb875;color:var(--primary-color,#1266ba)}.slots button:hover{border-color:var(--primary-color,#1266ba)}@media(max-width:640px){.slots{grid-template-columns:1fr}header button{padding:9px}h2{font-size:17px}.hero{padding:20px}.pair{padding:16px}}';
    style.textContent+='.hero img{border-radius:11px;background:white}.hero strong{margin-right:auto}.tools button:disabled{opacity:.45;cursor:default}[hidden]{display:none!important}';

    style.textContent+='.group{border-top:1px solid #8598b34a;margin:18px 0;padding:6px 0 10px}.group h3{margin:16px 0 10px}.columns{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px 20px;align-items:start}.columns .row{margin:6px 0}.columns input,.columns select{min-width:0}.entity-row{position:relative}.entity-row input{width:calc(100% - 80px)}.clear-entity{min-width:0;width:72px;padding:12px 0}.results{position:absolute;z-index:4;top:100%;left:0;right:0;max-height:min(320px,45vh);overflow:auto;overscroll-behavior:contain;padding:6px;border-radius:12px;background:var(--card-background-color,white);border:1px solid #8598b36b;box-shadow:0 8px 28px #12254a27}.results button{display:block;text-align:left;width:100%;border:0;padding:10px;overflow-wrap:anywhere}.results button:hover,.results button.current,.results button[aria-selected=true]{background:#268ac81c}.results span{display:block;color:var(--secondary-text-color,#526578);margin-top:4px}.empty{padding:12px}.scope{margin:0 0 18px;align-items:center}.scope select{flex:1;min-width:170px}.scope span:empty{display:none}.reading{display:grid;grid-template-columns:1fr 1fr 2fr;gap:8px;align-items:center;padding:10px 0;overflow-wrap:anywhere}.reading+.reading{border-top:1px solid #8598b32b}.source{color:var(--secondary-text-color,#526578)}.row:has(input[type=checkbox]){display:flex;gap:12px;align-items:center}.row:has(input[type=checkbox]) label{margin:0}.save{margin:16px 0 0}.check{width:100%;margin-top:10px;color:var(--primary-color,#1266ba)}header{z-index:6}.snapshot{scroll-margin-top:96px}.row label{overflow-wrap:anywhere}@media(max-width:700px){.columns{grid-template-columns:minmax(0,1fr)}.group h3{margin:10px 0}.reading{grid-template-columns:1fr 1fr}.source{grid-column:1/-1}main{padding:14px 10px 42vh}form{padding:16px}header{padding:10px}}';
    style.textContent+='.tag-head{display:flex;align-items:center;gap:8px}.tag-head h3,.tag-name{flex:1}.auto-hint{font-size:14px;line-height:1.6;color:var(--secondary-text-color);margin:4px 0 12px}.tag-count{font-weight:600;font-variant-numeric:tabular-nums}.tag-head button{border-radius:9px;padding:9px 13px}.tag-name{background:transparent;text-align:left;border-color:transparent;font-weight:600;overflow-wrap:anywhere}.tag{border:1px solid #8598b34a;margin:10px 0;padding:8px;border-radius:14px}.tag:has(.tag-body:not([hidden])){border-color:var(--primary-color,#0288d1)}.tag-body{padding:12px}.tag-toolbar select{flex:1;min-width:180px}.tag-toolbar{align-items:center}.tag-toolbar .tag-add{white-space:nowrap}.tag-body .columns{align-items:end}.tags .error{padding:10px}.tags .status button{margin-left:10px}@media(max-width:600px){.tag-head{gap:4px}.tag-head button{padding:10px 9px}.tag-body{padding:6px}.tag-toolbar select{flex-basis:100%}.tag-toolbar button{flex:1}}';
    style.textContent+="header{display:grid;grid-template-columns:1fr auto 1fr}header button:first-child{justify-self:start}header button:last-child{justify-self:end}header h2{text-align:center}button.save:disabled{color:var(--disabled-text-color,#64748b);background:var(--secondary-background-color,#e5e7eb);border-color:var(--divider-color,#cbd5e1);opacity:1;cursor:not-allowed}";
    style.textContent+=`
      .tag-body .function-card{min-width:0;margin:16px 0 0;border:none;border-top:1px solid #8598b34a;padding:12px 0 0}
      .tag-body .function-card>h3{display:none}
      .tag-body .function-card .columns{align-items:start}
      .tag-name{min-width:0;overflow-wrap:anywhere}
      .tag-body .columns>*{min-width:0}
    `;
    const head=this.node("header",undefined,this.shadowRoot);
    const b=this.button("← 返回",head,()=>this.back());b.disabled=this.busy;
    const w=this.stepWords();this.node("h2",this.flow?(w.title||"键盘设置"):"DialtaroKeyX1",head);
    if(["custom","standard"].includes(this.flow?.step_id)&&this.flow.description_placeholders?.editor){
      const info=JSON.parse(this.flow.description_placeholders.editor);
      head.querySelector("h2").textContent=(info.kind==="standard"?"标准":"组合")+(info.titles[info.icon]||"设备")+"设置";
    }
    if(this.flow&&this.flow.step_id!=="devices"){
      this.button("关闭 ×",head,()=>this.submit(this.flow.type==="menu"?{next_step_id:"devices"}:{_nav:"devices"}));
    }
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
    const spec=["add","edit_device"].includes(step)?null:JSON.parse(this.flow.description_placeholders?.editor||"null");
    if(spec||this.flow.data_schema?.some(f=>f.selector?.entity))this.entityIndex();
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
      // NavigationSchema exposes optional fields so Back works without validation.
      if(field.name==="name"&&["add","edit_device","identity"].includes(step)){
        input.required=true;input.maxLength=32;input.pattern=".*\\S.*";
        input.id="device-display-name";row.querySelector("label").htmlFor=input.id;
      }else if(step==="remove"&&field.name==="confirm"){
        input.id="confirm-remove";input.required=true;
        row.querySelector("label").htmlFor=input.id;
      }else if(input.type!=="checkbox")input.required=Boolean(field.required);
      input.addEventListener("input",()=>{this.dirty=true;});input.addEventListener("change",()=>{this.dirty=true;});
      if(this.flow.step_id==="custom"&&field.name==="category"&&this.flow.description_placeholders?.category)row.hidden=true;
      input.disabled=this.busy;inputs.push([field,input]);
    }
    this.arrange(form,step,spec);
    if(spec)this.editor=new ControlEditor(this,form,spec);
    if(readings.length||spec){
      this.refreshReadings=()=>{readings.forEach(refresh=>refresh());this.editor?.refresh();this.conditionalFields(step);};
      this.refreshReadings();
    }
    const source=["add","edit_device"].includes(step);
    const field=name=>inputs.find(([f])=>f.name===name)?.[1];
    const kind=field("kind"),icon=field("icon"),entity=field("entity"),mode=field("mode");
    if(step==="mapping"||this.editor?.main){
      const check=this.button("检查反馈",form,()=>send(false,true));
      check.className="check";
    }
    const submit=this.node("button","",form,"save");submit.type="submit";submit.disabled=this.busy;
    const {index,count}=this.flow.description_placeholders||{};
    const original=this.flow.description_placeholders?.original_entity;
    const hasNext=()=>source?step==="add":
      step==="custom"&&!this.editor||step==="control"&&mode?.value==="entity"||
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
      this.editor?.sync();
      submit.disabled=this.busy||Boolean(this.editor?.standard&&!this.editor.restored)||step==="remove"&&!field("confirm")?.checked;
      submit.textContent=hasNext()?"下一步配置":"保存设置";
    };
    form.addEventListener("input",()=>{const section=main.querySelector(".snapshot");if(section)section.hidden=true});
    for(const [,el] of inputs)el.addEventListener("change",()=>{
      const section=main.querySelector(".snapshot");if(section)section.hidden=true;
      if(source&&(el===icon||el===kind)&&kind.value==="standard")this.checkSource();
      this.conditionalFields(step);update();
    });
    update();
    const send=(stay,preview=false)=>{
      if(step==="remove"&&!field("confirm")?.checked)return;
      const values={_save_stay:stay};
      if((source||spec||step==="mapping")&&form.querySelector(".scope:not([hidden])"))values._scope=this.scope;
      if(preview)values._preview=true;
      for(const [f,input] of inputs){
        if(!form.contains(input)||input.matches(":disabled")||input.parentElement.hidden&&f.name!=="category")continue;
        if(input.resolve){
          const id=input.resolve();
          const valid=!id||this.records.has(id)&&(!input.domains.length||input.domains.includes(id.split(".")[0]))||id===f.description?.suggested_value;
          const outside=source&&f.name==="entity"&&id&&id!==original&&this.scope&&this.records.get(id)?.deviceId!==this.scope;
          input.setCustomValidity(outside?"请选择当前设备的实体，或切换到全部设备":valid?"":"请从候选列表选择实体");
          if(id)values[f.name]=id;
        }else if(input.type==="checkbox")values[f.name]=input.checked;
        else if(input.value!==""||(input.type!=="number"&&input.tagName!=="SELECT"))values[f.name]=input.type==="number"?Number(input.value):input.value;
      }
      if(this.editor&&!this.editor.box.hidden){
        const data=this.editor.serialize();
        if(!data)return;
        values._editor=data;
        if(this.editor.main)values.count=data.items.length;
        this.flow.description_placeholders.editor=JSON.stringify({...spec,data});
      }
      if(!preview&&form.reportValidity&&!form.reportValidity())return;
      if(preview&&inputs.some(([,el])=>form.contains(el)&&el.resolve&&!el.matches(":disabled")&&!el.reportValidity()))return;
      if(source&&values.kind!=="standard")delete values.entity;
      if(step==="add"&&values.kind==="standard")values._next=true;
      if(step==="edit_device"&&values.kind==="standard"&&original!==undefined&&values.entity!==original&&
         !confirm("更换为新的标准实体会清空原有控制项，确认保存？"))return;
      const oldIcon=this.flow.description_placeholders?.original_icon;
      if(step==="edit_device"&&values.kind==="combined"&&oldIcon&&(original||oldIcon!==values.icon)&&
         !confirm("切换后需要重新配置标签。保存新标签后会替换原控制项，继续？"))return;
      this.submit(values);
    };
    if(spec)form.noValidate=true;
    form.addEventListener("submit",event=>{event.preventDefault();if(!this.busy)send(!hasNext());});
  }
}
// One draft for the entire device. Values are not written until the form is saved.
class ControlEditor {
  constructor(panel,form,spec){
    this.p=panel;this.spec=spec;this.data=spec.data;this.items=[...spec.data.items];
    this.main=spec.kind==="custom";this.standard=spec.kind==="standard";
    this.box=panel.node("section",undefined,form,"group tags");
    form.insertBefore(this.box,panel.field("pulse_interval")?.parentElement||null);
    this.features=new Map();this.open=new Set();this.seq=0;this.pickers=[];
    this.bindings=new Map();
    for(const [key,group] of panel.cardGroups){
      this.bindings.set(key,group.querySelector("h3").textContent);
      group.disabled=true;group.remove();
    }
    this.invalidate=()=>{
      panel.dirty=true;panel.notice="";
      if(this.message)this.message.textContent="";
      const old=panel.shadowRoot.querySelector(".snapshot");if(old)old.hidden=true;
      const status=panel.shadowRoot.querySelector(".status");if(status)status.textContent="";
    };
    this.box.addEventListener("input",this.invalidate);
    this.box.addEventListener("change",this.invalidate);
    if(this.main){
      const input=panel.field("count");
      if(input){input.disabled=true;input.parentElement.hidden=true;}
    }
    if(this.standard){
      this.source=spec.entity;
      this.icon=spec.icon;
      this.catalog=spec.catalog;
      this.drawn=true;
      this.loadStandard();
    }else{
      this.restoreTags();
      this.sync();
    }
  }
  loadStandard(){
    const p=this.p;
    this.box.replaceChildren();
    const ready=features=>{
      if(!p.shadowRoot.contains(this.box))return;
      const save=this.box.closest("form")?.querySelector("button.save");
      if(save)save.disabled=p.busy;
      if(!features&&!Array.isArray(this.data.base)){
        if(save)save.disabled=true;
        p.node("div","暂时无法读取设备功能，已保留原有配置。",this.box,"status");
        if(!p.busy)p.button("重新读取设备",this.box,()=>this.loadStandard());
        return;
      }
      this.available=features||[];
      for(const f of this.available){
        if(!f.supported&&f.kind!=="readonly"&&!this.data.base?.includes(f.key))continue;
        const label=this.icon==="tv"?({track:"选集",source:"信号源"}[f.key]||f.label):f.label;
        this.bindings.set(f.key,label);
      }
      // An old, unfiltered entity already has controls. Never prefill a new device.
      this.data.base??=[...this.bindings.keys()].slice(0,8-this.items.length);
      for(const key of this.data.base)if(!this.bindings.has(key)){
        const template=this.catalog.find(t=>t.features[this.source.split(".")[0]]===key);
        this.bindings.set(key,template?.label||key);
      }
      this.restoreTags();
      this.draw();
      if(!features&&!p.busy&&p.records.has(this.source)){
        p.button("重新读取设备",this.message,()=>{this.features.delete(this.source);this.retryFeatures()});
      }
    };
    if(p.busy||!p.records.has(this.source))ready(null);
    else this.lookup(this.source,ready);
  }
  retryFeatures(){
    // Preserve edits when retrying a failed capability lookup.
    const data=this.items.length?this.serialize():{base:[],items:[]};
    if(!data)return;
    this.data=data;this.items=[...data.items];
    this.open.clear();this.bindings.clear();this.restored=false;this.loadStandard();
  }
  restoreTags(){
    // Native controls retain their command keys, including media overrides
    // and composite feedback mappings, but participate in the same tag list.
    const rows=new Map();
    for(const native of this.data.base||[]){
      const label=this.data.names?.[native]||this.spec.aliases?.[native]||
        this.spec.cards?.[native]||this.bindings.get(native)||native;
      rows.set(native,{mode:"native",native,label});
    }
    this.items.forEach((item,i)=>rows.set("x"+(i+1),item));
    this.items=[];
    for(const key of this.data.order||[]){
      if(rows.has(key)){this.items.push(rows.get(key));rows.delete(key);}
    }
    this.items.push(...rows.values());
    this.restored=true;
  }
  sync(){
    const p=this.p;
    const shared=p.field("state_entity")?.resolve();
    const source=this.standard?this.spec.entity:this.main?this.boundSource():
      shared?.startsWith(this.spec.kind+".")?shared:"";
    const icon=this.spec.icon;
    if(this.drawn&&this.source===source&&this.icon===icon)return;
    this.source=source;this.icon=icon;
    this.catalog=this.spec.catalog;
    this.drawn=true;this.draw();
  }
  // Don't start service calls on every keystroke or on the busy render.
  lookup(id,cb){
    if(!id||this.p.busy||!this.p.records.has(id))return;
    if(!this.features.has(id)){
      const route="c5_keyboard/"+encodeURIComponent(this.p.entryId)+"/features?entity_id="+encodeURIComponent(id);
      this.features.set(id,this.p._hass.callApi("GET",route).then(v=>v.features).catch(()=>{this.features.delete(id);return null}));
    }
    this.features.get(id).then(list=>{if(this.box.parentNode&&this.p.shadowRoot.contains(this.box))cb(list);});
  }
  get used(){return this.items.length;}
  row(parent,title){
    const row=this.p.node("div",undefined,parent,"row");
    this.p.node("label",title,row);return row;
  }
  input(parent,title,key,tag="input"){
    const row=this.row(parent,title),el=this.p.node(tag,undefined,row);
    el.id="tag-"+(++this.seq);el.dataset.key=key;
    row.firstChild.htmlFor=el.id;el.disabled=this.p.busy;
    return el;
  }
  text(parent,title,item,key,max=10,changed=null){
    const el=this.input(parent,title,key);
    el.value=item[key]??"";el.maxLength=max;
    el.oninput=()=>{item[key]=el.value;if(changed)changed(el.value)};
    return el;
  }
  select(parent,title,key,options,value,cb){
    const el=this.input(parent,title,key,"select");
    for(const [k,label] of options)this.p.node("option",label,el).value=k;
    el.value=value;el.onchange=()=>cb(el.value);return el;
  }
  pick(parent,title,item,key,domains,changed){
    const el=this.input(parent,title,key),value=item[key]||"",readings=[];
    this.p.picker(el,{name:"tag"+this.seq,selector:{entity:{domain:domains}}},el.parentElement,value,readings);
    el.value=el.entityLabel||value;readings[0]();
    this.pickers.push({el,value,refresh:readings[0]});
    el.addEventListener("change",()=>{
      const id=el.resolve();
      if(!this.valid(el,value))return;
      if(id!==(item[key]||"")){item[key]=id;changed?.(id);}
    });
    return el;
  }
  valid(el,old){
    const id=el.resolve();
    const ok=!id||id===old||this.p.records.has(id)&&el.domains.includes(id.split(".")[0]);
    el.setCustomValidity(ok?"":"请从候选列表选择实体");
    return ok;
  }
  refresh(){for(const {el,refresh} of this.pickers||[])if(this.box.contains(el))refresh();}
  // A single directly bound entity is enough for optional matching. Never
  // silently reuse old defaults, a feedback sensor or a remote from another row.
  boundSource(){
    const ids=new Set(this.items.filter(x=>x.mode==="entity"&&x.entity).map(x=>x.entity));
    if(ids.size!==1)return "";
    const [id]=ids;
    return this.spec.primary_domains.includes(id.split(".")[0])?id:"";
  }
  // A template can bind automatically only to a real capability or to a
  // unique button on the same HA device. Names never become remote commands.
  match(names){
    const p=this.p,device=p.records.get(this.source)?.deviceId;
    if(!device||(p.scope&&p.scope!==device)||!names?.length||this.icon==="lock")return "";
    const candidates=[...p.records.values()].filter(r=>{
      if(!["button","input_button"].includes(r.domain)||r.deviceId!==device||p._hass.states[r.id]?.state==="unavailable")return false;
      const raw=[r.name,p._hass.entities?.[r.id]?.original_name,r.id.split(".")[1]];
      return raw.some(v=>v&&names.some(n=>{
        const text=v.trim().toLowerCase(),alias=n.toLowerCase();
        return text===alias||text.endsWith(" "+alias)||text.endsWith("_"+alias);
      }));
    });
    return candidates.length===1?candidates[0].id:"";
  }
  make(t,auto=false){
    if(!t)return {label:"",mode:"buttons",single:true,up_label:"执行",down_label:""};
    const item={template:t.id,label:t.label},id=this.scopedSource();
    const feature=t.features[id?.split(".")[0]];
    if(feature&&this.available?.some(f=>f.key===feature&&f.supported))
      return {...item,mode:"entity",entity:id,feature};
    if(t.readonly){
      const attr=t.feedback_attribute;
      const attrs=this.p._hass.states[id]?.attributes||{};
      const found=id&&(attr?this.p.attributes(this.p._hass.states[id],"feedback").some(([k])=>k===attr):
        t.id==="status"||id.startsWith("sensor.")&&t.id===attrs.device_class);
      if(auto&&!found)return;
      return {...item,mode:"readonly",feedback:found?id:"",feedback_attribute:found?attr||"":""};
    }
    const up=this.match(t.match_up),down=this.match(t.match_down);
    if(auto&&(!up||!t.single&&(!down||up===down)))return;
    Object.assign(item,{single:t.single,up_label:t.up_label,down_label:t.down_label});
    if(!up&&!down&&!id&&Object.keys(t.features).length)
      return {template:t.id,label:t.label,mode:"entity"};
    return {...item,mode:"buttons",up,down};
  }
  add(item){
    if(!item||this.used>=8)return;
    this.items.push(item);this.open.add(item);this.invalidate();this.draw();
    const label=this.box.querySelector(".tag:last-child input[data-key=label]");
    label?.focus();label?.select();
  }
  autoFill(){
    let count=0;
    for(const t of this.catalog){
      if(this.used>=8)break;
      if(this.items.some(x=>x.template===t.id||x.label===t.label))continue;
      const item=this.make(t,true);
      if(!item||this.items.some(x=>x.mode===item.mode&&
        (item.mode==="entity"?x.entity===item.entity&&x.feature===item.feature:
         item.mode==="readonly"?x.feedback===item.feedback&&x.feedback_attribute===item.feedback_attribute:
         x.up===item.up||item.down&&x.down===item.down)))continue;
      this.items.push(item);count++;
    }
    if(count){this.invalidate();this.draw();}
    this.message.textContent=count?"已添加 "+count+" 项，尚未保存":"没有可唯一匹配的新功能";
  }
  draw(){
    const p=this.p,box=this.box;
    if(this.main)this.source=this.boundSource();
    this.pickers=[];box.replaceChildren();
    const head=p.node("div",undefined,box,"tag-head");
    p.node("h3","自定义标签",head);
    this.counter=p.node("span","",head,"tag-count");
    if(this.standard&&!this.used){
      p.node("div","未添加标签时，键盘会显示设备支持的功能和状态。添加后仅显示你选的标签。",box,"auto-hint");
    }
    for(const group of p.cardGroups.values()){
      group.disabled=true;group.remove();
    }
    const list=p.node("div",undefined,box,"tag-list");
    this.items.forEach((item,i)=>this.card(list,item,i));
    const bar=p.node("div",undefined,box,"tools tag-toolbar");
    this.choose=p.node("select",undefined,bar);
    this.choose.setAttribute("aria-label","标签模板");
    p.node("option","自定义（空白标签）",this.choose).value="";
    if(this.spec.cards){
      const active=this.items.some(x=>x.mode==="native");
      const source=p.field("state_entity");
      if(source){source.parentElement.hidden=!active;source.disabled=!active||p.busy;}
      const fill=p.shadowRoot.querySelector(".scope button");
      if(fill)fill.hidden=!active;
      p.conditionalFields("mapping");
    }
    const presets=p.node("optgroup",undefined,this.choose);presets.label="常用功能";
    const used=this.items.map(x=>x.native);
    for(const [key,title] of this.bindings){
      if(!used.includes(key))p.node("option",title,presets).value="native:"+key;
    }
    for(const t of this.catalog){
      const key=this.standard?t.features[this.source.split(".")[0]]:t.id;
      if(this.bindings.has(key))continue;
      const opt=p.node("option",t.label,presets);opt.value=t.id;
      opt.disabled=this.items.some(x=>x.template===t.id);
    }
    this.plus=p.button("添加标签",bar,()=>{
      const value=this.choose.value;
      if(value.startsWith("native:")){
        const native=value.slice(7);
        this.add({mode:"native",native,label:this.bindings.get(native)});
      }else this.add(this.make(this.catalog.find(t=>t.id===value)));
    });
    this.plus.className="tag-add primary";
    this.choose.onchange=()=>this.capacity();
    this.matchButton=this.main&&this.source&&this.icon!=="lock"?
      p.button("匹配常用功能",bar,()=>this.autoFill()):null;
    this.message=p.node("div","",box,"status");this.message.setAttribute("role","status");
    this.loading=Boolean(!this.standard&&this.source&&p.records.has(this.source));
    if(!this.standard)this.available=null;
    if(this.loading){
      const host=this.choose;
      this.lookup(this.source,features=>{
        if(this.choose!==host)return;
        this.loading=false;this.available=features;
        if(!features){
          this.message.textContent="无法读取设备功能";
          p.button("重试",this.message,()=>this.draw());
        }
        this.capacity();
      });
    }
    this.capacity();
  }
  capacity(){
    const stop=this.used>=8||this.p.busy;
    this.counter.textContent=this.used+" / 8";
    this.choose.disabled=stop;
    this.plus.disabled=stop||!!this.choose.value&&this.loading&&!this.choose.value.startsWith("native:");
    if(this.matchButton)this.matchButton.disabled=stop||this.loading;
  }
  clearBinding(item){
    const group=this.p.cardGroups.get(item.native);
    if(group){
      for(const [,input] of this.p.inputs){
        if(!group.contains(input))continue;
        input.value="";
        input.setCustomValidity("");
        if(input.tagName==="SELECT"){input.initial="";input.source=undefined;input.signature=undefined;}
      }
      const details=group.querySelector("details");
      if(details)details.open=false;
    }
    delete item.native;
  }
  card(list,item,i){
    const p=this.p,card=p.node("div",undefined,list,"tag");
    const head=p.node("div",undefined,card,"tag-head");
    const body=p.node("div",undefined,card,"tag-body");
    const name=p.button("",head,()=>{
      if(this.open.has(item))this.open.delete(item);else this.open.add(item);
      update();
    });
    name.className="tag-name";
    const update=()=>{
      body.hidden=!this.open.has(item);
      name.textContent=(body.hidden?"▸ ":"▾ ")+(i+1)+"  "+(item.label||"新标签");
      name.setAttribute("aria-expanded",String(!body.hidden));
    };
    update();
    for(const [delta,title] of [[-1,"↑"],[1,"↓"]]){
      const j=i+delta;
      const btn=p.button(title,head,()=>{
        [this.items[i],this.items[j]]=[this.items[j],item];
        this.invalidate();this.draw();
      });
      btn.setAttribute("aria-label",(delta>0?"下移":"上移")+(item.label||"标签"));
      btn.disabled=p.busy||j<0||j>=this.items.length;
    }
    p.button("删除",head,()=>{
      this.clearBinding(item);
      this.items.splice(i,1);this.open.delete(item);this.invalidate();this.draw();
    }).className="danger";
    const columns=p.node("div",undefined,body,"columns");
    const label=this.text(columns,"标签名称",item,"label",5,update);
    label.required=true;
    body.addEventListener("invalid",()=>{this.open.add(item);update();},true);
    const modes=[["entity","设备功能"],["single","单击控制"],["buttons","双向控制"],["readonly","仅显示状态"]];
    const current=item.native?"entity":item.single?"single":item.mode;
    this.select(columns,"操作方式","mode",modes,current,v=>{
      if(item.native)this.clearBinding(item);
      item.single=v==="single";
      item.mode=item.single?"buttons":v;
      this.defaults(item);
      this.invalidate();this.draw();
    });
    if(current==="entity"&&this.bindings.size){
      const options=[["","指定实体"]];
      for(const [key,title] of this.bindings){
        if(!this.items.some(x=>x!==item&&x.native===key))
          options.push([key,(this.standard?"本设备 · ":"组合控制 · ")+title]);
      }
      if(options.length>1)this.select(columns,"功能来源","binding",options,item.native||"",v=>{
        if(item.native)this.clearBinding(item);
        if(v){
          item.native=v;item.mode="native";
          if(!item.label)item.label=this.bindings.get(v);
        }else{
          item.mode="entity";this.defaults(item);
        }
        this.invalidate();this.draw();
      });
    }
    if(item.native){
      const group=p.cardGroups.get(item.native);
      if(group){group.disabled=p.busy;body.append(group);}
      return;
    }
    if(item.mode==="entity"){
      this.pick(columns,"控制实体",item,"entity",this.spec.domains,()=>{
        delete item.feature;delete item.step;this.draw();
      });
      this.feature(columns,item);
    }else if(item.mode!=="readonly"){
      for(const side of item.single?["up"]:["up","down"]){
        const direction=item.single?"单击":side==="up"?"顺时针":"逆时针";
        const remote=item[side]?.startsWith("remote.");
        this.pick(columns,direction+"动作",item,side,[...this.spec.actions,"remote"],id=>{
          delete item[side+"_command"];delete item[side+"_remote_device"];
          if(remote||id.startsWith("remote."))this.draw();
        });
        this.text(columns,direction+"提示",item,side+"_label",8,()=>{item.manual_order=true;});
        if(remote){
          this.text(columns,direction+"指令",item,side+"_command",96).required=true;
          this.text(columns,direction+"遥控目标（可选）",item,side+"_remote_device",96);
        }
      }
    }
    this.pick(columns,item.mode==="readonly"?"显示内容":"独立状态反馈（可选）",item,"feedback",
      [...this.spec.domains,"remote"],()=>{delete item.feedback_attribute;this.draw()});
    if(item.feedback){
      const attrs=p.attributes(p._hass.states[item.feedback],"feedback");
      const options=[["","自动读取"],...attrs.map(([k,v])=>[k,k+" · "+p.formatValue(v)])];
      const attr=item.feedback_attribute;
      if(attr&&!options.some(([k])=>k===attr))options.push([attr,attr]);
      this.select(columns,"反馈属性","feedback_attribute",options,attr||"",v=>item.feedback_attribute=v);
    }
    this.text(columns,"显示单位（可选）",item,"unit",8);
    if(this.main&&this.icon==="climate")
      this.select(columns,"遥控记忆","role",[["auto","自动"],["power","电源"],["temperature","温度"],["fan","风速"],["mode","模式"]],item.role||"auto",v=>item.role=v);
  }
  scopedSource(){
    return !this.p.scope||this.p.records.get(this.source)?.deviceId===this.p.scope?this.source:"";
  }
  defaults(item){
    const t=this.catalog.find(x=>x.id===item.template);
    if(item.mode==="entity"&&!item.entity)item.entity=this.scopedSource()||"";
    if(item.mode==="buttons"){
      if(!item.up_label||["执行","增加"].includes(item.up_label))item.up_label=t?.up_label||(item.single?"执行":"增加");
      if(!item.single&&!item.down_label)item.down_label=t?.down_label||"减少";
    }
  }
  feature(columns,item){
    const p=this.p;
    const choice=this.select(columns,"功能","feature",[[item.feature||"",item.feature||"请选择控制实体"]],item.feature||"",v=>{
      item.feature=v;delete item.step;this.draw();
    });
    choice.disabled=true;
    this.lookup(item.entity,features=>{
      if(!this.box.contains(choice))return;
      choice.replaceChildren();
      const options=features?.filter(f=>f.supported)||[];
      if(!item.feature){
        const template=this.catalog.find(t=>t.id===item.template);
        const suggested=template?.features[item.entity.split(".")[0]];
        if(options.some(f=>f.key===suggested))item.feature=suggested;
      }
      const f=options.find(f=>f.key===item.feature);
      if(!f){
        const label=item.feature?item.feature+"（当前不可用）":!features?"读取失败":options.length?"请选择功能":"无可控功能";
        p.node("option",label,choice).value=item.feature||"";
      }
      for(const opt of options)p.node("option",opt.label,choice).value=opt.key;
      choice.value=item.feature||"";choice.disabled=p.busy||!options.length;
      if((f?.kind==="number"&&this.spec.steps[item.entity.split(".")[0]]?.includes(item.feature))||item.step!=null){
        const step=this.text(columns,"调节步长（可选）",item,"step");
        step.type="number";step.step=["temperature","value"].includes(item.feature)?"any":"1";
        step.min=step.step==="any"?"0.000001":"1";step.placeholder=String(f?.step??"");
      }
    });
  }
  serialize(){
    if(this.box.hidden)return;
    for(const {el,value} of this.pickers)if(this.box.contains(el)&&!this.valid(el,value)){el.reportValidity();return null;}
    const fail=(text,i)=>{
      if(i!==undefined){
        this.open.add(this.items[i]);this.draw();
        const card=this.box.querySelectorAll(".tag")[i];
        card.scrollIntoView?.({block:"center"});
        this.p.node("div",text,card,"error");
      }else this.message.textContent=text;
      return null;
    };
    if(!this.restored)return null;
    if(!this.standard&&!this.used)return fail("请至少添加一个标签");
    if(this.used>8)return fail("每台设备最多 8 个标签");
    const out={items:[]};
    if(!this.main)Object.assign(out,{base:[],names:{},order:[]});
    for(const [i,x] of this.items.entries()){
      const mode=x.mode,label=x.label.trim(),item={mode,label};
      const oldKey=x.native||x.key;
      if(!label)return fail("请输入 1–5 个字的标签名称",i);
      if([...label].length>5){
        if(!oldKey||this.spec.legacy_labels?.[oldKey]!==label)return fail("请输入 1–5 个字的标签名称",i);
        if(!x.native)item.key=oldKey;
      }
      if(x.native){
        out.base.push(x.native);out.names[x.native]=label;out.order.push(x.native);
        continue;
      }
      if(!this.main)out.order.push("x"+(out.items.length+1));
      for(const k of ["template","unit","role","feedback"])if(x[k])item[k]=x[k];
      if(x.feedback&&x.feedback_attribute)item.feedback_attribute=x.feedback_attribute;
      if(mode==="entity"){
        if(!x.entity||!x.feature)return fail("请选择控制实体和功能",i);
        item.entity=x.entity;item.feature=x.feature;
        if(x.step!=null&&x.step!=="")item.step=Number(x.step);
      }else if(mode==="readonly"){
        if(!x.feedback)return fail("请选择要显示的实体",i);
      }else{
        if(x.single)item.single=true;
        else if(x.manual_order)item.manual_order=true;
        for(const side of x.single?["up"]:["up","down"]){
          if(x[side])item[side]=x[side];
          if(x[side]?.startsWith("remote.")){
            const command=x[side+"_command"]?.trim();
            if(!command)return fail("请填写"+(x.single?"单击":side==="up"?"顺时针":"逆时针")+"遥控指令",i);
            item[side+"_command"]=command;
            const target=x[side+"_remote_device"]?.trim();
            if(target)item[side+"_remote_device"]=target;
          }
          if(x[side+"_label"])item[side+"_label"]=x[side+"_label"];
        }
        if(!item.up&&!item.down)return fail("请选择动作",i);
      }
      out.items.push(item);
    }
    return out;
  }
}
if(!customElements.get("dialtarokeyx1-settings-v21114"))customElements.define("dialtarokeyx1-settings-v21114",S3KeyboardSettings);
