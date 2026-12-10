// Admin configuration UI. Reuses HA's authenticated options flows and validators.
class S3KeyboardSettings extends HTMLElement {
  constructor() { super(); this.attachShadow({mode:"open"}); this.busy=false; this.flow=null; }
  set hass(value) { this._hass=value; if(this.isConnected&&!this.started) this.start(); }
  connectedCallback() { if(this._hass&&!this.started) this.start(); }
  node(tag,text,parent,cls) { const n=document.createElement(tag); if(text!==undefined)n.textContent=text; if(cls)n.className=cls; parent.append(n); return n; }
  button(text,parent,action) { const b=this.node("button",text,parent); b.type="button"; b.disabled=this.busy; b.addEventListener("click",action); return b; }
  async start() {
    this.started=true; this.busy=true; this.render();
    try { const r=await fetch("/c5-keyboard-assets/strings.json"); if(!r.ok)throw Error("无法读取界面文字"); this.words=await r.json(); await this.list(); }
    catch(e){this.error=e.message;this.busy=false;this.render();}
  }
  async list() { this.panels=await this._hass.callApi("GET","c5_keyboard"); this.flow=null; this.busy=false; this.render(); }
  async secureLink(panel,action) {
    const serial=prompt("输入键盘完整序列号（DialtaroKeyX1- 加 12 位大写十六进制）");
    if(!serial)return;
    if(!/^DialtaroKeyX1-[0-9A-F]{12}$/.test(serial.trim())){this.error="序列号格式不正确";this.render();return;}
    if(!confirm(action==="revoke"?"撤销后，这台键盘将无法继续访问该面板。":"生成新密钥会替换旧密钥，并要求厂商设备身份证明。请先完成设备登记、更新固件和上位机，再通过 USB 写入键盘。生成后此面板将开启厂商身份验证并停用旧令牌控制。"))return;
    await this.perform(async()=>{const r=await this._hass.callApi("POST","dialtarokeyx1/"+encodeURIComponent(panel)+"/links",{serial:serial.trim(),action});this.bundle=r.bundle;this.notice=r.revoked?"通信密钥已撤销":"密钥已生成，请复制到上位机的 HA 配对密钥框，再通过 USB 写入键盘。关闭此页后不再显示。";});
  }
  async securityPolicy(panel) {
    await this.perform(async()=>{
      const path="dialtarokeyx1/"+encodeURIComponent(panel)+"/links";
      const state=await this._hass.callApi("GET",path);
      const lines=state.links.map(x=>x.serial).join("\n")||"尚未配对";
      const enabled=!state.encrypted_only;
      if(!confirm("当前厂商身份验证："+(state.identity_only?"开启":"兼容模式")+"\n已配对设备：\n"+lines+"\n\n"+(enabled?"启用仅加密通信？请先确认键盘和上位机已使用独立通信密钥正常控制。旧令牌控制将被禁止。":"恢复兼容旧令牌通信？")))return;
      await this._hass.callApi("POST",path,{action:"policy",encrypted_only:enabled});
      this.notice=enabled?"已启用仅加密通信":"已恢复旧令牌兼容模式";
    });
  }
  async perform(fn) {
    if(this.busy)return;
    for(const [field,input] of this.inputs||[])field.description={...(field.description||{}),suggested_value:input.type==="checkbox"?input.checked:input.resolve?input.resolve():input.value};
    this.busy=true;this.error="";this.render();
    try { await fn(); }
    catch(e){this.error=e.message||"操作失败，请检查 HA 日志或网络";}
    finally{this.busy=false;this.render();}
  }
  async open(id) { await this.perform(async()=>{ this.panelId=id;this.notice="";this.dirty=false;this.flow=await this._hass.callApi("POST","config/config_entries/options/flow",{handler:id}); }); }
  async submit(data) {
    this.notice="";
    for(const f of this.flow?.data_schema||[])if(Object.hasOwn(data,f.name))f.description={...(f.description||{}),suggested_value:data[f.name]};
    await this.perform(async()=>{
      const next=await this._hass.callApi("POST","config/config_entries/options/flow/"+encodeURIComponent(this.flow.flow_id),data);
      if(next.type==="create_entry") {this.dirty=false;this.flow=await this._hass.callApi("POST","config/config_entries/options/flow",{handler:this.panelId});this.notice="设置已保存";}
      else if(next.type==="abort") {this.flow=null;await this.list();this.notice="配置已结束";}
      else {this.flow=next;if(next.saved&&!Object.keys(next.errors||{}).length){this.dirty=false;this.notice="设置已保存";}else if(data._save_stay)this.dirty=true;}
    });
  }
  async discard() {
    if(this.flow&&this.dirty&&!confirm("关闭会放弃本次尚未保存的配置，确定关闭？"))return false;
    if(this.flow)await this._hass.callApi("DELETE","config/config_entries/options/flow/"+encodeURIComponent(this.flow.flow_id));
    this.flow=null;return true;
  }
  async back() {
    if(!this.flow){history.pushState(null,"","/config/integrations/integration/c5_keyboard");window.dispatchEvent(new Event("location-changed"));return;}
    if(this.flow.step_id==="devices") {await this.perform(async()=>{if(await this.discard())await this.list();});return;}
    await this.submit(this.flow.type==="menu"?{next_step_id:"devices"}:{_nav:"back"});
  }
  stepWords() { return this.words?.options?.step?.[this.flow?.step_id]||this.words?.config?.step?.[this.flow?.step_id]||{}; }
  label(value) { return ({cool:"制冷",heat:"制热",dry:"除湿",fan_only:"送风",heat_cool:"自动冷暖",auto:"自动",low:"低速",medium:"中速",high:"高速",quiet:"静音",silent:"静音",turbo:"强劲",on:"开启",off:"关闭"})[value]||value; }
  entityName(entity,state) {
    if(typeof this._hass.formatEntityStateName==="function") {try {const name=this._hass.formatEntityStateName(state);if(name&&name!==entity)return name;} catch(e) {}}
    return state.attributes?.friendly_name||this._hass.entities?.[entity]?.name||"未命名设备";
  }
  format(text) { return (text||"").replace(/\{(\w+)\}/g,(_,k)=>this.flow?.description_placeholders?.[k]||""); }
  render() {
    this.inputs=[];
    this.shadowRoot.replaceChildren();
    const style=this.node("style",undefined,this.shadowRoot);
    style.textContent=`:host{display:block;color:var(--primary-text-color,#183048);background:var(--primary-background-color,#f5f7fa);min-height:100vh;font-family:var(--paper-font-body1_-_font-family,system-ui)}*{box-sizing:border-box}header{position:sticky;top:0;z-index:2;display:flex;align-items:center;justify-content:space-between;gap:12px;padding:16px;background:var(--card-background-color,white);border-bottom:1px solid #8884}h2{margin:0;font-size:20px}main{max-width:920px;padding:24px;margin:auto}button{border:1px solid #8885;border-radius:12px;background:var(--card-background-color,white);color:inherit;padding:12px 18px;font:inherit;cursor:pointer}button:hover{border-color:var(--primary-color,#0288d1)}button:disabled{opacity:.5;cursor:default}.choice-row{display:flex;align-items:center;gap:8px;margin:8px 0}.choice-row span{flex:1}.menu{display:block;width:100%;margin:12px 0;text-align:left;min-height:56px}.row{margin:20px 0}label{display:block;font-weight:600;margin-bottom:9px}input,select{font:inherit;background:var(--card-background-color,white);color:inherit;border:1px solid #8887;border-radius:10px;width:100%;padding:12px}input[type=checkbox]{width:24px;height:24px}.hint{white-space:pre-line;line-height:1.7;opacity:.75}.error{color:var(--error-color,#d32f2f);white-space:pre-line}.save{background:var(--primary-color,#0288d1);color:white;width:100%;margin:24px 0}form{background:var(--card-background-color,white);border-radius:16px;padding:20px}.status{padding:12px 0;min-height:24px}.entity-row input{width:calc(100% - 90px)}.clear-entity{margin-left:8px;min-width:76px}.save-top{background:var(--primary-color,#0288d1);color:white}`;
    const head=this.node("header",undefined,this.shadowRoot);
    const b=this.button("← 返回",head,()=>this.back());b.disabled=this.busy;
    const w=this.stepWords();this.node("h2",this.flow?(w.title||"键盘设置"):"DialtaroKeyX1",head);
    this.button("关闭 ×",head,()=>this.perform(async()=>{if(await this.discard()){history.pushState(null,"","/config/integrations/integration/c5_keyboard");window.dispatchEvent(new Event("location-changed"));}}));
    const main=this.node("main",undefined,this.shadowRoot);
    this.node("small","界面版本 2.9.0",main,"hint");
    this.node("div",this.busy?"正在处理…":this.notice||"",main,"status");
    if(this.error)this.node("p",this.error,main,"error");
    if(!this._hass?.user?.is_admin){this.node("p","请使用 HA 管理员账号配置。",main);return;}
    if(!this.flow){
      this.node("p","选择面板进入配置。在配置页点击“保存设置”写入 HA；当前面板选择页无需单独保存。",main,"hint");
      for(const p of this.panels||[]){this.button(p.name||p.panel_id,main,()=>{this.bundle=null;this.open(p.panel_id);}).className="menu";this.button("生成 / 更换通信密钥",main,()=>this.secureLink(p.panel_id,"create"));this.button("撤销通信密钥",main,()=>this.secureLink(p.panel_id,"revoke"));this.button("通信安全设置",main,()=>this.securityPolicy(p.panel_id));}
      if(this.bundle){const secret=this.node("textarea",undefined,main);secret.readOnly=true;secret.value=this.bundle;secret.style.cssText="width:100%;min-height:110px;margin-top:16px;font:inherit";secret.addEventListener("click",()=>secret.select());this.button("隐藏密钥",main,()=>{this.bundle=null;this.render();});}
      if(this.panels&&!this.panels.length)this.node("p","尚无面板，请在“设置 → 设备与服务 → 添加集成”中添加 DialtaroKeyX1。",main);
      return;
    }
    if(w.description)this.node("p",this.format(w.description),main,"hint");
    const errors=this.flow.errors||{};
    for(const [key,value] of Object.entries(errors))this.node("p",(this.words?.options?.error?.[value]||this.words?.config?.error?.[value]||value),main,"error");
    if(this.flow.type==="menu") {
      const entries=Array.isArray(this.flow.menu_options)?this.flow.menu_options:Object.keys(this.flow.menu_options||{});
      for(const key of entries){if(key==="devices"||key==="back"||key==="return")continue;this.button(key==="finish"?"保存设置":this.format((!Array.isArray(this.flow.menu_options)&&this.flow.menu_options[key])||w.menu_options?.[key]||key),main,()=>this.submit({next_step_id:key})).className="menu";}
      return;
    }
    if(this.flow.type!=="form"){this.node("p","此步骤请使用 HA 原生配置入口完成。",main);return;}
    const form=this.node("form",undefined,main);const inputs=[];this.inputs=inputs;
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
        this.node("p","按实际遥控器循环顺序排列，可用 ↑ ↓ 调整。",row,"hint");inputs.push([field,input]);continue;
      }
      if(selection) {
        input=this.node("select",undefined,row);
        if(!field.required){const o=this.node("option","留空",input);o.value="";}
        for(const item of selection.options||[]) {
          const o=this.node("option",typeof item==="string"?item:item.label,input);o.value=typeof item==="string"?item:item.value;
        }
      } else {
        input=this.node("input",undefined,row);
        input.type=field.type==="boolean"||selector.boolean?"checkbox":["integer","float","number"].includes(field.type)||selector.number?"number":"text";
        if(input.type==="number"){input.step="any";if(field.valueMin!==undefined)input.min=field.valueMin;if(field.valueMax!==undefined)input.max=field.valueMax;}
        if(selector.entity){
          const id="entities-"+field.name;input.setAttribute("list",id);const list=this.node("datalist",undefined,row);list.id=id;
          let domains=selector.entity.domain||selector.entity.filter?.domain;
          if(typeof domains==="string")domains=[domains];
          const map=new Map();const counts=new Map();
          for(const [entity,state] of Object.entries(this._hass.states||{}))if(!domains||domains.includes(entity.split(".")[0])){const name=this.entityName(entity,state);const count=(counts.get(name)||0)+1;counts.set(name,count);const label=count===1?name:name+"（同名 "+count+"）";map.set(label,entity);const o=this.node("option",undefined,list);o.value=label;}
          if(current&&!Array.from(map.values()).includes(current))map.set("已配置设备（当前不可用）",current);
          input.resolve=()=>map.get(input.value)||input.value;
          input.entityLabel=Array.from(map.entries()).find(x=>x[1]===current)?.[0];
          input.placeholder="搜索设备或功能名称";
          if(!field.required){
            row.className="row entity-row";
            const clear=this.button("清空",row,()=>{input.value="";input.entityLabel=undefined;this.dirty=true;clear.disabled=true;input.focus();});
            clear.className="clear-entity";clear.setAttribute("aria-label","清空此实体选择");clear.disabled=this.busy||!current;
            input.addEventListener("input",()=>{clear.disabled=this.busy||!input.value;});
          }
        }
      }
      const value=field.description?.suggested_value??field.default;
      if(input.type==="checkbox")input.checked=Boolean(value);else if(value!==undefined&&value!==null)input.value=input.entityLabel||String(value);
      if(input.type!=="checkbox")input.required=Boolean(field.required);
      input.addEventListener("input",()=>{this.dirty=true;});input.addEventListener("change",()=>{this.dirty=true;});
      input.disabled=this.busy;inputs.push([field,input]);
    }
    const submit=this.node("button","保存设置",form,"save");submit.type="submit";submit.disabled=this.busy;
    if(["add","edit_device"].includes(this.flow.step_id)){
      const kind=inputs.find(([f])=>f.name==="kind")?.[1];
      const entity=inputs.find(([f])=>f.name==="entity")?.[1];
      const update=()=>{if(entity){const row=entity.parentElement;row.hidden=kind?.value!=="standard";entity.disabled=row.hidden;}};
      if(kind)kind.addEventListener("change",update);update();
    }
    const send=stay=>{if(form.reportValidity&&!form.reportValidity())return;const values={_save_stay:stay};for(const [f,input] of inputs){if(input.type==="checkbox")values[f.name]=input.checked;else if(input.value!==""||(!input.resolve&&input.type!=="number"&&input.tagName!=="SELECT"))values[f.name]=input.type==="number"?Number(input.value):input.resolve?input.resolve():input.value;}if(["add","edit_device"].includes(this.flow.step_id)&&values.kind!=="standard")delete values.entity;this.submit(values);};
    form.addEventListener("submit",event=>{event.preventDefault();send(true);});
    if(["add","edit_device","custom","control","feature","mapping"].includes(this.flow.step_id))this.button("下一步配置 →",form,()=>send(false));
  }
}
if(!customElements.get("dialtarokeyx1-settings-v290"))customElements.define("dialtarokeyx1-settings-v290",S3KeyboardSettings);
