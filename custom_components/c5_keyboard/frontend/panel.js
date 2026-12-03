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
  async perform(fn) {
    if(this.busy)return;
    for(const [field,input] of this.inputs||[])field.description={...(field.description||{}),suggested_value:input.type==="checkbox"?input.checked:input.value};
    this.busy=true;this.error="";this.render();
    try { await fn(); }
    catch(e){this.error=e.message||"操作失败，请检查 HA 日志或网络";}
    finally{this.busy=false;this.render();}
  }
  async open(id) { await this.perform(async()=>{ this.flow=await this._hass.callApi("POST","config/config_entries/options/flow",{handler:id}); }); }
  async submit(data) {
    for(const f of this.flow?.data_schema||[])if(Object.hasOwn(data,f.name))f.description={...(f.description||{}),suggested_value:data[f.name]};
    await this.perform(async()=>{
      const next=await this._hass.callApi("POST","config/config_entries/options/flow/"+encodeURIComponent(this.flow.flow_id),data);
      if(next.type==="create_entry") {this.flow=null;await this.list();this.notice="设置已保存";}
      else if(next.type==="abort") {this.flow=null;await this.list();this.notice="配置已结束";}
      else this.flow=next;
    });
  }
  async discard() {
    if(this.flow&&!confirm("关闭会放弃本次尚未保存的配置，确定关闭？"))return false;
    if(this.flow)await this._hass.callApi("DELETE","config/config_entries/options/flow/"+encodeURIComponent(this.flow.flow_id));
    this.flow=null;return true;
  }
  async back() {
    if(!this.flow||this.flow.step_id==="devices") {await this.perform(async()=>{if(await this.discard())await this.list();});return;}
    await this.submit(this.flow.type==="menu"?{next_step_id:"devices"}:{_nav:"back"});
  }
  stepWords() { return this.words?.options?.step?.[this.flow?.step_id]||this.words?.config?.step?.[this.flow?.step_id]||{}; }
  format(text) { return (text||"").replace(/\{(\w+)\}/g,(_,k)=>this.flow?.description_placeholders?.[k]||""); }
  render() {
    this.inputs=[];
    this.shadowRoot.replaceChildren();
    const style=this.node("style",undefined,this.shadowRoot);
    style.textContent=`:host{display:block;color:var(--primary-text-color,#183048);background:var(--primary-background-color,#f5f7fa);min-height:100vh;font-family:var(--paper-font-body1_-_font-family,system-ui)}*{box-sizing:border-box}header{position:sticky;top:0;z-index:2;display:flex;align-items:center;justify-content:space-between;gap:12px;padding:16px;background:var(--card-background-color,white);border-bottom:1px solid #8884}h2{margin:0;font-size:20px}main{max-width:920px;padding:24px;margin:auto}button{border:1px solid #8885;border-radius:12px;background:var(--card-background-color,white);color:inherit;padding:12px 18px;font:inherit;cursor:pointer}button:hover{border-color:var(--primary-color,#0288d1)}button:disabled{opacity:.5;cursor:wait}.menu{display:block;width:100%;margin:12px 0;text-align:left;min-height:56px}.row{margin:20px 0}label{display:block;font-weight:600;margin-bottom:9px}input,select{font:inherit;background:var(--card-background-color,white);color:inherit;border:1px solid #8887;border-radius:10px;width:100%;padding:12px}input[type=checkbox]{width:24px;height:24px}.hint{white-space:pre-line;line-height:1.7;opacity:.75}.error{color:var(--error-color,#d32f2f);white-space:pre-line}.save{background:var(--primary-color,#0288d1);color:white;width:100%;margin:24px 0}form{background:var(--card-background-color,white);border-radius:16px;padding:20px}.status{padding:12px 0;min-height:24px}`;
    const head=this.node("header",undefined,this.shadowRoot);
    const b=this.button("← 返回",head,()=>this.back());b.disabled=this.busy||!this.flow;
    const w=this.stepWords();this.node("h2",this.flow?(w.title||"键盘设置"):"S3 键盘设置",head);
    this.button("关闭 ×",head,()=>this.perform(async()=>{if(await this.discard()){history.pushState(null,"","/config/integrations/integration/c5_keyboard");window.dispatchEvent(new Event("location-changed"));}}));
    const main=this.node("main",undefined,this.shadowRoot);
    this.node("div",this.busy?"正在处理…":this.notice||"",main,"status");
    if(this.error)this.node("p",this.error,main,"error");
    if(!this._hass?.user?.is_admin){this.node("p","请使用 HA 管理员账号配置。",main);return;}
    if(!this.flow){
      this.node("p","选择要配置的面板。修改后点击“保存并完成”才会写入 HA。",main,"hint");
      for(const p of this.panels||[])this.button(p.name||p.panel_id,main,()=>this.open(p.panel_id)).className="menu";
      if(this.panels&&!this.panels.length)this.node("p","尚无面板，请在“设置 → 设备与服务 → 添加集成”中添加 C5 / S3 Keyboard Controller。",main);
      return;
    }
    if(w.description)this.node("p",this.format(w.description),main,"hint");
    const errors=this.flow.errors||{};
    for(const [key,value] of Object.entries(errors))this.node("p",(this.words?.options?.error?.[value]||this.words?.config?.error?.[value]||value),main,"error");
    if(this.flow.type==="menu") {
      const entries=Array.isArray(this.flow.menu_options)?this.flow.menu_options:Object.keys(this.flow.menu_options||{});
      for(const key of entries)this.button(this.format((!Array.isArray(this.flow.menu_options)&&this.flow.menu_options[key])||w.menu_options?.[key]||key),main,()=>this.submit({next_step_id:key})).className="menu";
      return;
    }
    if(this.flow.type!=="form"){this.node("p","此步骤请使用 HA 原生配置入口完成。",main);return;}
    const form=this.node("form",undefined,main);const inputs=[];this.inputs=inputs;
    for(const field of this.flow.data_schema||[]) {
      if(field.name==="_nav")continue;
      const row=this.node("div",undefined,form,"row");
      this.node("label",(w.data?.[field.name]||field.name)+(field.required?" *":""),row);
      const selector=field.selector||{};const selection=selector.select;let input;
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
          for(const [entity,state] of Object.entries(this._hass.states||{}))if(!domains||domains.includes(entity.split(".")[0])){const o=this.node("option",state.attributes?.friendly_name||entity,list);o.value=entity;}
          input.placeholder="输入名称或实体 ID 搜索";
        }
      }
      const value=field.description?.suggested_value??field.default;
      if(input.type==="checkbox")input.checked=Boolean(value);else if(value!==undefined&&value!==null)input.value=String(value);
      if(input.type!=="checkbox")input.required=Boolean(field.required);
      input.disabled=this.busy;inputs.push([field,input]);
    }
    const submit=this.node("button","继续 / 保存本页",form,"save");submit.type="submit";submit.disabled=this.busy;
    form.addEventListener("submit",event=>{event.preventDefault();const values={};for(const [f,input] of inputs){if(input.type==="checkbox")values[f.name]=input.checked;else if(input.value!=="")values[f.name]=input.type==="number"?Number(input.value):input.value;}this.submit(values);});
  }
}
if(!customElements.get("s3-keyboard-settings"))customElements.define("s3-keyboard-settings",S3KeyboardSettings);
