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
    try { const r=await fetch("/c5-keyboard-assets/strings.json?v=299"); if(!r.ok)throw Error("无法读取界面文字"); this.words=await r.json(); await this.loadSettings(); }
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
  fitsControl(field,entity,state,name) {
    if(!/^(fan|mode)_(state|select|up|down)$/.test(field))return true;
    const domain=entity.split(".")[0],attrs=state.attributes||{};
    const fan=field.startsWith("fan_");
    if(domain==="climate")return !fan||attrs.fan_mode!=null||!!attrs.fan_modes?.length;
    if(domain==="fan")return fan;
    const text=(name+" "+(attrs.friendly_name||"")+" "+entity).toLowerCase();
    const options=Array.isArray(attrs.options)?attrs.options.join(" ").toLowerCase():"";
    const speed=/风速|风量|风力|风档|风挡|风速档位|风扇模式|fan[_ -]?(mode|speed|level|rate)|wind[_ -]?speed|feng_?su|windspeed/.test(text);
    const hvac=/制冷|制热|除湿|(?:^|[\s_.-])(cool|heat|dry|fan_only|hvac)(?:$|[\s_.-])/.test(options);
    const speeds=/低速|高速|低风|高风|微风|静音|强劲|(?:^|\s)(low|medium|high|turbo|quiet)(?:$|\s)/.test(options);
    if(hvac&&!speeds)return !fan;
    if(speed||speeds)return fan;
    if(/模式|(?:^|[._ -])(?:mode|hvac|mo_?shi)(?:$|[._ -])/.test(text))return !fan;
    if(/温度|设温|湿度|开机|关机|扫风|摆风|temperature|(?:^|[._ -])(?:temp|swing|humidity|power)(?:$|[._ -])/.test(text)||attrs.device_class==="temperature"||/°[CF]|℃|℉/.test(attrs.unit_of_measurement||""))return false;
    return true;
  }
  temperatureReading(id) {
    const state=this._hass.states?.[id];
    if(!state||state.state==="unavailable")return "—";
    const a=state.attributes||{},target=a.target_temperature??a.target_temp??a.set_temperature;
    const raw=id.startsWith("climate.")?(a.temperature??target):/^(number|input_number)\./.test(id)?state.state:target??state.state;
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
    if(this.flow.step_id==="devices"){this.dashboard(main);return;}
    const device=this.flow.description_placeholders?.device;
    if(device&&["device","remove"].includes(this.flow.step_id))this.node("h3",device,main);
    const errors=this.flow.errors||{};
    for(const [key,value] of Object.entries(errors))this.node("p",(this.words?.options?.error?.[value]||this.words?.config?.error?.[value]||value),main,"error");
    if(this.flow.type==="menu") {
      const entries=Array.isArray(this.flow.menu_options)?this.flow.menu_options:Object.keys(this.flow.menu_options||{});
      for(const key of entries){if(key==="devices"||key==="back"||key==="return")continue;this.button(key==="finish"?"保存设置":this.format((!Array.isArray(this.flow.menu_options)&&this.flow.menu_options[key])||w.menu_options?.[key]||key),main,()=>this.submit({next_step_id:key})).className="menu";}
      return;
    }
    if(this.flow.type!=="form"){this.node("p","此步骤请使用 HA 原生配置入口完成。",main);return;}
    const form=this.node("form",undefined,main);const inputs=[];this.inputs=inputs;
    const readings=[],names=new Map(),counts=new Map();
    if(this.flow.data_schema?.some(f=>f.selector?.entity)){
      for(const [id,state] of Object.entries(this._hass.states||{})){
        const name=this.entityName(id,state);
        names.set(id,name);counts.set(name,(counts.get(name)||0)+1);
      }
    }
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
        const draw=()=>{box.replaceChildren();order.forEach((v,i)=>{const line=this.node("div",undefined,box,"choice-row");this.node("span",this.label(v),line);const up=this.button("↑",line,()=>{[order[i-1],order[i]]=[order[i],order[i-1]];draw();});up.disabled=this.busy||i===0;const down=this.button("↓",line,()=>{[order[i+1],order[i]]=[order[i],order[i+1]];draw();});down.disabled=this.busy||i===order.length-1;this.button("移除",line,()=>{order.splice(i,1);draw();});});const add=this.node("select",undefined,box);for(const v of options.filter(x=>!order.includes(x))){const o=this.node("option",this.label(v),add);o.value=v;}const b=this.button("添加选项",box,()=>{if(add.value){order.push(add.value);draw();}});b.disabled=this.busy||!options.some(x=>!order.includes(x));if(input.value!==order.join(","))this.dirty=true;input.value=order.join(",");};draw();
        inputs.push([field,input]);continue;
      }
      if(selection) {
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
        if(selector.entity){
          const id="entities-"+field.name;input.setAttribute("list",id);const list=this.node("datalist",undefined,row);list.id=id;
          const filter=selector.entity.filter;
          const domains=[selector.entity.domain,...(Array.isArray(filter)?filter:[filter]).map(f=>f?.domain)].flat().filter(Boolean);
          const map=new Map();
          for(const [entity,name] of names){
            if(domains.length&&!domains.includes(entity.split(".")[0]))continue;
            if(!this.fitsControl(field.name,entity,this._hass.states[entity],name))continue;
            const label=counts.get(name)>1?name+"（"+entity+"）":name;
            map.set(label,entity);
            const o=this.node("option",undefined,list);o.value=label;
          }
          if(current&&!Array.from(map.values()).includes(current))map.set("已配置设备（当前不可用）",current);
          input.resolve=()=>map.get(input.value)||input.value;
          input.entityLabel=Array.from(map.entries()).find(x=>x[1]===current)?.[0];
          input.placeholder="搜索设备或功能名称";input.autocomplete="off";
          if(["temperature_value","temperature_state"].includes(field.name)){
            const label=row.querySelector("label"),title=label.textContent;
            const refresh=()=>{
              const id=input.resolve();
              const text=id?title+" · "+this.temperatureReading(id):title;
              if(label.textContent!==text)label.textContent=text;
              if(input.title!==id)input.title=id;
            };
            readings.push(refresh);input.addEventListener("input",refresh);input.addEventListener("change",refresh);
          }
          if(!field.required){
            row.className="row entity-row";
            const clear=this.button("清空",row,()=>{input.value="";input.entityLabel=undefined;this.dirty=true;clear.disabled=true;this.refreshReadings?.();input.focus();});
            clear.className="clear-entity";clear.setAttribute("aria-label","清空此实体选择");clear.disabled=this.busy||!current;
            input.addEventListener("input",()=>{clear.disabled=this.busy||!input.value;});
          }
        }
      }
      const value=field.description?.suggested_value??field.default;
      if(input.type==="checkbox")input.checked=Boolean(value);else if(value!==undefined&&value!==null)input.value=input.entityLabel||String(value);
      if(input.type!=="checkbox")input.required=Boolean(field.required);
      input.addEventListener("input",()=>{this.dirty=true;});input.addEventListener("change",()=>{this.dirty=true;});
      if(this.flow.step_id==="custom"&&field.name==="category"&&this.flow.description_placeholders?.category)row.hidden=true;
      input.disabled=this.busy;inputs.push([field,input]);
    }
    if(readings.length){this.refreshReadings=()=>readings.forEach(refresh=>refresh());this.refreshReadings();}
    const step=this.flow.step_id;
    const source=["add","edit_device"].includes(step);
    const field=name=>inputs.find(([f])=>f.name===name)?.[1];
    const kind=field("kind"),icon=field("icon"),entity=field("entity"),mode=field("mode");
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
    for(const el of [kind,icon,mode])if(el)el.addEventListener("change",update);
    update();
    const send=stay=>{if(form.reportValidity&&!form.reportValidity())return;const values={_save_stay:stay};for(const [f,input] of inputs){if(input.type==="checkbox")values[f.name]=input.checked;else if(input.value!==""||(!input.resolve&&input.type!=="number"&&input.tagName!=="SELECT"))values[f.name]=input.type==="number"?Number(input.value):input.resolve?input.resolve():input.value;}if(["add","edit_device"].includes(this.flow.step_id)&&values.kind!=="standard")delete values.entity;this.submit(values);};
    form.addEventListener("submit",event=>{event.preventDefault();if(!this.busy)send(!hasNext());});
  }
}
if(!customElements.get("dialtarokeyx1-settings-v299"))customElements.define("dialtarokeyx1-settings-v299",S3KeyboardSettings);
