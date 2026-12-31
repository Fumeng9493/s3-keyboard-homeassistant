const {JSDOM}=require('jsdom'),fs=require('node:fs'),assert=require('node:assert/strict');
const {window:w}=new JSDOM('<html></html>',{runScripts:'outside-only',url:'http://localhost/'});
const dir=require('node:path').join(__dirname,'../custom_components/c5_keyboard');
const version=fs.readFileSync(dir+'/panel.py','utf8').match(/panel-v(\d+)\.js/)[1];
w.eval(fs.readFileSync(dir+'/frontend/panel-v'+version+'.js','utf8'));
const panel=w.document.createElement('dialtarokeyx1-settings-v'+version);
w.document.body.append(panel);
panel._hass={user:{is_admin:true},states:{'climate.ac':{attributes:{friendly_name:'ac'}}}};
const root=panel.shadowRoot;
let sent;
panel.submit=d=>{sent=d};
const submit=()=>{sent=null;root.querySelector("form").dispatchEvent(new w.Event('submit',{cancelable:true}));return sent};
const field=k=>panel.inputs.find(([f])=>f.name===k)[1];
const make=(name,values)=>({name,default:values[0],selector:{select:{options:values.map(value=>({value,label:value}))}}});
const icons="空调 灯光 音箱 窗帘 风扇 智能开关 插座 电视 门锁 扫地机器人 加湿器 温度计".split(' ');
const inputs=[{name:"name"},make("icon",icons),make("kind",["standard","combined"]),{name:"entity",selector:{entity:{domain:["climate"]}}}];
const change=(k,v)=>{field(k).value=v;field(k).dispatchEvent(new w.Event("change"))};
const check=next=>{assert.equal(root.querySelectorAll("form button.save").length,1);assert.equal(root.querySelector("button.save").textContent,next?"下一步配置":"保存设置");assert.equal(submit()._save_stay,!next)};
panel.words=JSON.parse(fs.readFileSync(dir+"/frontend/strings.json","utf8"));
for(const step_id of ["add","edit_device"]){
 panel.flow={type:"form",step_id,data_schema:inputs};panel.render();
 assert.equal(field("name").parentElement.querySelector("label").textContent,"设备显示名称");
 assert(field("name").required);assert.equal(field("name").maxLength,32);
 for(const kind of ["standard","combined"]){
   change("kind",kind);field("entity").value="ac";
   for(const invalid of ["","   ","　"]){
     change("name",invalid);assert.equal(submit(),null);
   }
 }
 change("name","客厅设备");
 assert.equal(field('icon').options.length,12);
 for(const label of icons){
  change('icon',label);assert.deepEqual([...field('kind').options].map(o=>o.textContent),["标准"+label,"组合"+label]);
  change('kind','combined');assert.equal(field('entity').parentElement.hidden,true);check(step_id==="add");assert(!sent._next);assert(!('entity' in sent));
  change('kind','standard');assert.equal(field('entity').parentElement.hidden,false);field('entity').value='ac';check(step_id==="add");assert.equal(sent.entity,'climate.ac');
  assert.equal(!!sent._next,step_id==="add");assert(!sent._editor);assert(!root.querySelector(".tags"));
 }
}
{
 const originalConfirm=w.confirm;
 panel.flow={type:"form",step_id:"edit_device",description_placeholders:{original_entity:"climate.old"},data_schema:inputs};
 panel.render();change("name","卧室空调");field("entity").value="ac";
 w.confirm=()=>false;assert.equal(submit(),null);
 w.confirm=()=>true;check(false);assert(!sent._next);assert.equal(sent.entity,"climate.ac");
 w.confirm=originalConfirm;
}
for(const [step_id,index,next] of [["custom",0,true],["control",1,true],["control",2,false],["feature",1,true],["feature",2,false],["mapping",1,false]]){
 panel.flow={type:"form",step_id,description_placeholders:{index:String(index),count:"2"},data_schema:[make("mode",["buttons","entity"])]};panel.render();check(next);
 if(step_id==="control"){change('mode','entity');check(true)}
}
const sn="DialtaroKeyX1-"+"A".repeat(12);
for(const selected_serial of ["",sn]){
 panel.flow={type:"menu",step_id:"devices",description_placeholders:{selected_serial},menu_options:{keyboard_0:"默认布局",keyboard_1:sn}};panel.render();
 assert.equal(root.querySelector('.hero img').getAttribute('src'),'/c5-keyboard-brand/icon.png');
 const buttons=[...root.querySelectorAll('.tools button')];assert.deepEqual(buttons.map(b=>b.textContent),["新建/更新密钥","停用密钥"]);
 const input=root.querySelector('.tools input');assert.equal(input.value,selected_serial);assert.equal(buttons[1].disabled,!selected_serial);
 input.value=sn;input.dispatchEvent(new w.Event("input"));assert(!buttons[1].disabled);
 input.value="unknown";input.dispatchEvent(new w.Event("input"));assert(buttons[1].disabled);
}
console.log("PASS panel: 12 devices x 2 modes x add/edit, final vs intermediate action, key activation and disable, local brand");

const reading=(friendly_name,state,attrs={})=>({state,attributes:{friendly_name,...attrs}});
const prefix="空调 红外空调控制 ";
const states={
 'select.ac_mode':reading(prefix+'模式','cool',{options:['cool','heat','dry']}),
 'select.ac_fan_mode':reading(prefix+'风速模式','low',{options:['low','medium','high']}),
 'number.ac_setpoint':reading(prefix+'温度','28',{target_temperature:26,unit_of_measurement:'°C'}),
 'sensor.ac_old':reading(prefix+'温度','26'),
 'number.fan_speed':reading(prefix+'风速','2'),
 'sensor.temp':reading(prefix+'温度计','19',{device_class:'temperature'}),
 'climate.with_fan':reading('空调一','cool',{fan_mode:'low',temperature:28}),
 'climate.no_fan':reading('空调二','cool',{temperature:27})
};
panel.hass={...panel._hass,states};
const pick=(name,domain,id)=>({name,description:{suggested_value:id},selector:{entity:{filter:[{domain}]}}});
panel.flow={type:"form",step_id:"mapping",data_schema:[
 pick("mode_select","select","select.ac_mode"),
 pick("fan_select","select"),
 pick("fan_state",["select","number","sensor","climate"]),
 pick("temperature_value",["number"],"number.ac_setpoint"),
 pick("temperature_state",["number","sensor","climate"],"number.ac_setpoint")
]};panel.render();
const names=k=>panel.candidates(field(k)).map(x=>x.r.label).sort().join("|");
assert.equal(names("mode_select"),prefix+"模式");
assert.equal(names("fan_select"),prefix+"风速模式");
assert.equal(names("fan_state"),[prefix+"风速模式",prefix+"风速","空调一"].sort().join("|"));
const ref=field("temperature_state"), setter=field("temperature_value");
assert.equal(ref.value,setter.value);
assert(ref.value.includes("number.ac_setpoint"));
assert(ref.parentElement.querySelector('label').textContent.includes('28 °C'));
change("fan_state",prefix+"风速");
states["number.ac_setpoint"].state="29";
panel.hass={...panel._hass,states};
assert.equal(field("temperature_state"),ref);
assert(ref.parentElement.querySelector('label').textContent.includes('29 °C'));
const data=submit();assert.equal(data.fan_state,"number.fan_speed");assert.equal(data.temperature_state,data.temperature_value);assert.equal(data.temperature_value,"number.ac_setpoint");
ref.parentElement.querySelector(".clear-entity").click();
assert(!submit().temperature_state);
console.log("PASS mixed-domain search, duplicate names, live setpoint, mapping submit");

const props=JSON.stringify({power:['on','power'],temperature:['target_temperature','temperature','set_temp'],mode:['mode'],fan:['fan_level','fan_mode'],feedback:['current_temperature','status']});
const attr=name=>({name}),offer=(name,domain)=>pick(name,domain);
const key=(el,k)=>el.dispatchEvent(new w.KeyboardEvent('keydown',{key:k,cancelable:true}));
const trigger=(el,type="change")=>el.dispatchEvent(new w.Event(type,{bubbles:true}));
const grouped={
  'number.ac1':reading('设定温度','28',{min:16,max:30,step:1}),
  'number.ac2':reading('设定温度','21'),
  'sensor.ambient':reading('当前温度','24',{device_class:'temperature'}),
  'select.mode':reading('运行模式','heat',{options:['cool','heat']}),
  'select.fan':reading('风速','low',{options:['low','high']}),
  'remote.ac':reading('卧室遥控器','on',{'ac.target-temperature':28,'ac.mode':'cool','ac.fan-level':3,current_temperature:21,'token.temperature':22}),
  'sensor.extra':reading('其他温度','30'),
  'number.unknown':reading('目标温度','unavailable'),
  'button.inc':reading("温度+","unknown"),'button.dec':reading("温度-","unknown"),
  'button.lamp':reading("亮度+","unknown"),
  'light.lamp':reading('台灯','on'), 'switch.plug':reading("插座","on")
};
const entities=Object.fromEntries(Object.keys(grouped).map(k=>[k,{device_id:k==="number.ac2"?"bed2":"bed1"}]));
panel.hass={user:{is_admin:true},states:grouped,devices:{bed1:{name:'空调',area_id:'r1'},bed2:{name:'空调',area_id:'r2'}},
  areas:{r1:{name:'书房'},r2:{name:'客厅'}},entities};
panel.flow={type:"form",step_id:"mapping",description_placeholders:{kind:'climate',attributes:props},data_schema:[
 {name:'name',default:'空调'},offer("state_entity",["climate","remote","sensor"]),offer("temperature_value",["number","select"]),
 offer("temperature_state",["number","sensor","remote"]),attr('temperature_attribute'),offer("mode_select","select"),offer("fan_select","select"),
 offer("temperature_up",["button","remote"]),attr('temperature_up_command'),offer("temperature_down",["button","remote"]),attr('temperature_down_command'),
 attr('remote_device'),attr('fan_attribute'),attr('mode_attribute')
]};panel.render();
assert.equal(panel.candidates(field('temperature_value'),'客厅 空调 温度')[0].r.id,'number.ac2');
for(const path of ["frontend/strings.json","strings.json","translations/zh-Hans.json","translations/en.json"]){
 const words=JSON.parse(fs.readFileSync(dir+"/"+path,"utf8"));
 for(const scope of ["config","options"]){
   const fields=words[scope].step.mapping.data;
   assert.equal(fields.mode_up,"模式上一项按钮");
   assert.equal(fields.mode_down,"模式下一项按钮");
   assert.equal(fields.temperature_up,"温度升高按钮");
   assert.equal(fields.temperature_down,"温度降低按钮");
   assert(!Object.values(fields).some(text=>/[＋+－−-]/.test(text)));
 }
}
{
 const original=panel.flow;
 for(const [problem,expected] of [[undefined,"暂无控制项"],["设备不可用","设备不可用"],["设备状态未知","设备状态未知"]]){
  const section=w.document.createElement("div");
  panel.flow={description_placeholders:{preview:"[]",preview_problem:problem}};
  panel.feedbackPanel(section);
  assert.equal(section.textContent,"反馈检查"+expected);
 }
 panel.flow=original;
}
for(const [name,label] of [["空调 温度＋","空调 温度升高"],["温度－","温度降低"],["音量 +","音量增加"],
 ["风速−","风速减小"],["色温-","色温降低"],["亮度+","亮度增加"],["湿度-","湿度降低"],["电视 频道+","电视 下一频道"],
 ["Wi-Fi 2.4G","Wi-Fi 2.4G"],["温度-5°C","温度-5°C"],["C++","C++"]]){
 assert.equal(panel.buttonCaption(name),label);
}
for(const query of ["温度+","温度升高"]){
 const rows=panel.candidates(field("temperature_up"),query);
 assert.equal(rows.length,1);assert.equal(rows[0].r.id,"button.inc");
 assert.equal(rows[0].r.label,"温度升高");
}
assert.equal(panel.records.get("button.dec").label,"温度降低");
assert.equal(panel.candidates(field('temperature_state')).some(x=>x.r.id==='sensor.ambient'),false);
assert.equal(panel.candidates(field('temperature_up')).some(x=>['button.dec','button.lamp'].includes(x.r.id)),false);
const scope=root.querySelector('.scope select');scope.value='bed1';trigger(scope);
root.querySelector('.scope button').click();
assert.equal(field('temperature_value').resolve(),'number.ac1');
assert.equal(field('mode_select').resolve(),'select.mode');
assert.equal(field('fan_select').resolve(),'select.fan');
assert.equal(field('temperature_up').value,'');
field("state_entity").pick("remote.ac");
assert.deepEqual([...field("temperature_attribute").options].map(x=>x.value),["","ac.target-temperature"]);
change("temperature_attribute","ac.target-temperature");
field("temperature_up").pick("remote.ac");
assert(field("temperature_up_command").required);
assert(!field('remote_device').disabled);
root.querySelector('.check').click();assert(sent._preview);
assert.equal(submit(),null);
change('temperature_up_command','temp_up');
assert.equal(submit().temperature_up_command,'temp_up');
assert.equal(sent.temperature_attribute,'ac.target-temperature');
field("temperature_up").pick("button.inc");
assert.equal(field("temperature_up").value,"温度升高");
assert.equal(submit().temperature_up,"button.inc");
assert(!('temperature_up_command' in submit()));
assert(!('remote_device' in sent));
field("temperature_value").value="温度";trigger(field("temperature_value"),"input");key(field("temperature_value"),"ArrowDown");key(field("temperature_value"),"Enter");
assert.equal(field("temperature_value").resolve(),"number.ac1");
field("temperature_state").pick("sensor.extra");
assert.equal(field('temperature_attribute').value,'');
field("temperature_value").value="blah";trigger(field("temperature_value"),"input");assert.equal(submit(),null);
panel.flow={type:"form",step_id:"control",description_placeholders:{attributes:props,index:"1",count:"1"},data_schema:[
 make("mode",["entity","single","buttons","readonly"]),attr("up_command"),attr("down_command"),
 offer("up",["button","remote"]),offer("entity",["light"]),offer("feedback",["remote","sensor"]),attr("feedback_attribute")
]};panel.render();
change("mode","single");field("up").pick("remote.ac");change('up_command','play');
field('feedback').pick("remote.ac");change('feedback_attribute','ac.mode');
assert.equal(submit().up_command,'play');assert.equal(sent.feedback_attribute,'ac.mode');assert.equal(sent.up,'remote.ac');
change("mode","entity");field("entity").pick("light.lamp");assert.equal(submit().entity,'light.lamp');assert(!('feedback' in sent));assert(!('up_command' in sent));
change("mode","readonly");assert(!('entity' in submit()));assert.equal(sent.feedback,'remote.ac');
panel.flow={type:"form",step_id:"remote",data_schema:[{name:"mode_choices",default:"cool,heat"},{name:"initial_mode",default:"cool"}]};
panel.render();[...root.querySelectorAll('.choice-row button')].find(x=>x.textContent==='移除').click();assert.equal(field('initial_mode').value,"heat");
console.log('PASS room filtering, unique matching, positive/negative direction, properties, named commands, preview, mode changes, editable calibration');

async function testTags(){
 const tick=()=>new Promise(done=>setTimeout(done,0));
 const features=[{key:"volume",kind:"number",label:"音量",supported:true},{key:"mute",kind:"toggle",label:"静音",supported:false}];
 const mock={
  "media_player.tv":reading("电视","playing",{volume_level:.3}),
  "button.next":reading("电视 频道+","unknown"),
  "button.previous":reading("电视 频道-","unknown"),
  "button.foreign":reading("电视 频道+","unknown"),
  "button.home":reading("电视 主页","unknown"),
  "button.home_duplicate":reading("电视 首页","unknown"),
  "sensor.power":reading("今日用电","35",{unit_of_measurement:"kWh"}),
  "remote.tv":reading("遥控器","on")
 };
 panel.entryId="test";
 panel.hass={user:{is_admin:true},states:mock,
  entities:Object.fromEntries(Object.keys(mock).map(id=>[id,{device_id:id==="button.foreign"?"other":"tv"}])),
  callApi:async(method,url)=>{assert.equal(method,"GET");assert(url.includes("test/features?entity_id="));return {features}}};
 const spec={icon:"tv",kind:"custom",titles:{tv:"电视"},data:{items:[]},primary_domains:["media_player"],
  domains:["media_player","sensor"],steps:{media_player:["volume"]},actions:["button","script"],
  catalog:[{id:"volume",label:"音量",features:{media_player:"volume"}},
   {id:"channel",label:"频道",features:{},match_up:["频道+"],match_down:["频道-"],up_label:"频道+",down_label:"频道-"},
   {id:"home",label:"主页",single:true,features:{},match_up:["主页","首页"],up_label:"主页"},
   {id:"mute",label:"静音",features:{media_player:"mute"}}]};
 const info=(props={})=>({editor:JSON.stringify({...spec,...props}),category:"media_player"});
 const types=["climate","light","media_player","cover","fan","switch","socket","tv","lock","vacuum","humidity","temperature"];
 for(const [index,icon] of types.entries()){
   for(const standard of [true,false]){
     const mapped=!standard&&["climate","light"].includes(icon);
     const kind=standard?"standard":mapped?icon:"custom";
     const contents={icon,kind,titles:{[icon]:icons[index]},data:{items:[]}};
     if(standard||mapped)contents.data.base=[];
     if(standard)contents.entity="media_player.tv";
     if(mapped)contents.cards={power:"开关"};
     panel.flow={type:"form",step_id:mapped?"mapping":kind,
       data_schema:mapped?[offer("power_on","button")]:[],
       description_placeholders:info(contents)};
     panel.flow.description_placeholders.device_scope="tv";
     panel.render();await tick();
     assert.equal(root.querySelector(".scope select").value,"tv");
     assert.equal(!!root.querySelector(".auto-hint"),standard);
     assert.equal(root.querySelectorAll(".tag,.function-picker,.base-list,.function-card,input[type=checkbox]").length,0);
     assert.equal(root.querySelectorAll(".tag-add").length,1);
     assert.equal(panel.editor.choose.value,"");assert.equal(panel.editor.used,0);
     const checkEmpty=()=>{
       const result=submit();
       if(standard){
         assert.deepEqual(JSON.parse(JSON.stringify(result._editor)),{base:[],names:{},order:[],items:[]});
         assert(!root.textContent.includes("请至少添加一个标签"));
       }else{
         assert.equal(result,null);
         assert(root.textContent.includes("请至少添加一个标签"));
       }
     };
     checkEmpty();
     panel.editor.plus.click();
     assert.equal(root.querySelectorAll(".tag").length,1);
     assert.equal(root.querySelector("[data-key=label]").value,"");
     assert.equal(root.querySelector("[data-key=label]").maxLength,5);
     assert.deepEqual(Array.from(root.querySelector("[data-key=mode]").options,o=>o.textContent),
                      ["设备功能","单击控制","双向控制","仅显示状态"]);
     assert.equal(submit(),null);
     root.querySelector(".tag .danger").click();assert.equal(panel.editor.used,0);
     checkEmpty();
   }
 }
 console.log("PASS all 12 categories x standard/combined: empty tag list, one add action, no fixed function selectors");
 const tag=(name,i=0)=>root.querySelectorAll(".tag")[i].querySelector('[data-key="'+name+'"]');
 const update=(input,value,event="change")=>{input.value=value;input.dispatchEvent(new w.Event(event,{bubbles:true}));};
 panel.flow={type:"form",step_id:"custom",data_schema:[],description_placeholders:info({
   data:{items:[{mode:"buttons",key:"c1",label:"客厅电源开关",up:"button.next",single:true}]},
   legacy_labels:{c1:"客厅电源开关"}})};
 panel.render();
 assert.equal(tag("label").value,"客厅电源开关");
 assert.equal(submit()._editor.items[0].key,"c1");
 update(tag("label"),"卧室电源开关","input");assert.equal(submit(),null);
 update(tag("label"),"卧室总开关","input");assert.equal(submit()._editor.items[0].label,"卧室总开关");
 panel.flow={type:"form",step_id:"custom",data_schema:[{name:"name",default:"客厅"},make("category",["media_player"]),{name:"count",type:"integer",default:4},{name:"pulse_interval",type:"float",default:.15}],description_placeholders:info()};
 panel.render();
 assert.equal(root.querySelector("button.save").textContent,"保存设置");
 assert.equal(submit(),null);
 assert(!root.querySelector('[data-key=primary],[data-key=remote],[data-key=remote_device]'));
 assert.equal(root.querySelectorAll(".tag-add").length,1);
 assert(!root.querySelector(".tags").textContent.includes("添加功能"));
 assert(!root.querySelector(".tags").textContent.includes("匹配常用功能"));
 assert.equal(panel.editor.choose.value,"");
 update(panel.editor.choose,"volume");panel.editor.plus.click();
 assert.equal(tag("mode").value,"entity");
 tag("entity").pick("media_player.tv");await tick();
 assert.equal(tag("feature").value,"volume");
 panel.editor.matchButton.click();await tick();
 assert.equal(panel.editor.used,2);
 assert.equal(tag("feature").value,"volume");
 assert.equal(tag("up",1).resolve(),"button.next");
 assert.equal(tag("down",1).resolve(),"button.previous");
 update(tag("step"),"3","input");
 root.querySelector(".tag-add").click();await tick();
 update(tag("label",2),"自定显示","input");
 update(tag("mode",2),"readonly");tag("feedback",2).pick("sensor.power");
 let data=submit();
 assert.equal(data._save_stay,true);assert.equal(data.count,3);
 assert.equal(data._editor.items[0].step,3);
 assert.equal(data._editor.items[2].feedback,"sensor.power");
 root.querySelectorAll(".tag")[1].querySelector('button[aria-label^=上移]').click();
 root.querySelectorAll(".tag")[1].querySelector(".danger").click();await tick();
 data=submit();
 assert.equal(data.count,2);assert.equal(data._editor.items[0].label,"频道");
 assert.equal(tag("feedback",1).resolve(),"sensor.power");
 assert(!root.querySelector('[data-key=remote]'));
 update(panel.editor.choose,"home");panel.editor.plus.click();
 assert.equal(tag("mode",2).value,"single");
 assert(!tag("up_command",2));assert(!tag("down",2));
 tag("up",2).pick("remote.tv");await tick();
 assert.equal(tag("mode",2).value,"single");
 assert.equal(submit(),null);assert(root.textContent.includes("请填写单击遥控指令"));
 update(tag("up_remote_device",2),"tv","input");
 update(tag("up_command",2),"HOME","input");
 root.querySelector(".check").click();
 assert(sent._preview&&!sent._save_stay);
 assert(sent._editor.items[2].single&&sent._editor.items[2].up_command==="HOME");
 assert.equal(sent._editor.items[2].up,"remote.tv");
 assert(!sent._editor.primary&&!sent._editor.remote);
 const current=sent._editor;
 panel.flow.description_placeholders=info({data:{...current,primary:"media_player.tv",remote:"remote.old"}});
 panel.render();await tick();
 assert.equal(tag("up",2).resolve(),"remote.tv");
 assert(!root.querySelector('[data-key=primary]'));
 assert.equal(tag("up_remote_device",2).value,"tv");
 assert.equal(tag("up_command",2).value,"HOME");
 assert.equal(panel.editor.source,"");
 assert.equal(panel.editor.choose.value,"");
 update(tag("mode",2),"buttons");tag("down",2).pick("button.previous");
 const mixed=submit()._editor.items[2];
 assert.equal(mixed.up,"remote.tv");assert.equal(mixed.up_command,"HOME");
 assert.equal(mixed.down,"button.previous");assert(!mixed.down_command);
 tag("down",2).pick("remote.tv");update(tag("down_command",2),"BACK","input");
 update(tag("down_remote_device",2),"receiver","input");
 const both=submit()._editor.items[2];
 assert.equal(both.up_remote_device,"tv");assert.equal(both.down_remote_device,"receiver");
 tag("up",2).pick("button.next");assert(!tag("up_command",2));assert(!tag("up_remote_device",2));
 assert.equal(submit()._editor.items[2].down_command,"BACK");
 update(tag("mode",2),"single");
 const x=submit()._editor.items[2];assert(x.single&&x.up==="button.next"&&!x.down&&!x.up_command&&!x.down_command&&!x.down_remote_device);
 panel.render();assert.equal(tag("mode",2).value,"single");
 for(const [kind,roles] of [["light",["power","brightness","color_temperature"]],["climate",["power","mode","fan","temperature"]]]){
   const cards=Object.fromEntries(roles.map(key=>[key,key]));
   panel.flow={type:"form",step_id:"mapping",data_schema:[
     ...roles.map(key=>({name:key+(key==="power"?"_on":"_up"),default:"keep"})),
     {name:"pulse_interval",type:"float",default:.15}],
     description_placeholders:info({kind,cards,data:{items:[],base:[]}})};
   panel.render();
   assert.equal(root.querySelector(".tags").nextElementSibling,field("pulse_interval").parentElement);
   assert.equal(panel.editor.used,0);assert.equal(submit(),null);
   assert.equal(root.querySelectorAll(".base-list,.function-picker,.function-card,.tag,input[type=checkbox]").length,0);
   assert(!root.textContent.includes("选择功能"));
   assert.equal(root.querySelectorAll(".tag-add").length,1);
   assert.equal(panel.editor.choose.value,"");
   for(const role of roles){
     update(panel.editor.choose,"native:"+role);panel.editor.plus.click();
     assert(root.querySelector(".tag:last-child").contains(panel.cardGroups.get(role)));
     assert(![...panel.editor.choose.options].some(o=>o.value==="native:"+role));
   }
   update(tag("label"),"空调电源开关","input");assert.equal(submit(),null);
   update(tag("label"),"客厅总开关","input");
   const saved=submit()._editor;
   assert.equal(saved.names.power,"客厅总开关");
   assert.deepEqual([...saved.base],roles);
   assert.deepEqual([...saved.order],roles);
   root.querySelector(".tag .danger").click();
   assert(!root.contains(panel.cardGroups.get("power")));
   assert(!Object.hasOwn(submit(),"power_on"));
   assert.equal(panel.editor.used,roles.length-1);
   update(panel.editor.choose,"native:power");panel.editor.plus.click();
   assert.equal(field("power_on").value,"");
   field("power_on").value="new";
   assert.equal(submit().power_on,"new");
   assert.deepEqual([...submit()._editor.base],[...roles.slice(1),"power"]);
 }
 for(let i=0;i<4;i++){
  root.querySelector(".tag-add").click();
  update(tag("label",i+4),"按键"+i,"input");
  tag("up",i+4).pick("button.next");
 }
 assert(root.querySelector(".tag-add").disabled);assert.equal(submit()._editor.items.length,4);
 root.querySelectorAll(".tag")[4].querySelector('button[aria-label^=上移]').click();
 const interleaved=submit()._editor;
 assert.deepEqual([...interleaved.order],["mode","fan","temperature","x1","power","x2","x3","x4"]);
 panel.render();await tick();
 assert.equal(tag("label",3).value,"按键0");
 assert.equal(tag("mode",4).value,"entity");assert.equal(tag("binding",4).value,"power");
 assert(root.querySelector(".tag-add").disabled);
 root.querySelector(".danger").click();assert(!root.querySelector(".tag-add").disabled);
 features.push({key:"track",kind:"relative",label:"选集",supported:true});
 panel.flow={type:"form",step_id:"standard",data_schema:[{name:"_nav"}],description_placeholders:info({kind:"standard",entity:"media_player.tv",data:{base:[],items:[]}})};
 panel.render();await tick();
 assert.equal(panel.editor.used,0);assert.deepEqual([...submit()._editor.base],[]);
 assert.equal(root.querySelectorAll(".tag,.base-list,input[type=checkbox]").length,0);
 assert(!root.textContent.includes("标准功能"));
 assert(root.querySelector(".auto-hint").textContent.includes("设备支持的功能和状态"));
 assert(!root.querySelector("button.save").disabled);
 panel.editor.plus.click();
 assert(!root.querySelector(".auto-hint"));
 update(tag("label"),"卧室音量","input");
 update(tag("mode"),"entity");update(tag("binding"),"volume");
 assert.deepEqual([...submit()._editor.base],["volume"]);
 assert.equal(sent._editor.names.volume,"卧室音量");
 update(tag("mode"),"single");tag("up").pick("button.next");
 assert.equal(submit()._editor.items[0].label,"卧室音量");
 assert.deepEqual([...sent._editor.base],[]);
 panel.flow={type:"form",step_id:"standard",data_schema:[{name:"_nav"}],description_placeholders:info({kind:"standard",entity:"media_player.tv",aliases:{volume:"旧音量"}})};
 panel.render();await tick();
 assert.equal(root.querySelector("button.save").textContent,"保存设置");
 assert.equal(panel.editor.source,"media_player.tv");
 assert.deepEqual([...submit()._editor.items],[]);
 assert.equal(panel.editor.used,2);
 assert.equal(tag("label").value,"旧音量");
 assert.equal(root.querySelectorAll(".tag").length,2);
 root.querySelector(".tag-add").click();await tick();
 update(tag("label",2),"自定","input");tag("up",2).pick("button.next");
 assert.deepEqual([...submit()._editor.base],["volume","track"]);
 assert.equal(submit()._editor.items[0].up,"button.next");
 root.querySelectorAll(".tag .danger")[2].click();await tick();
 root.querySelectorAll(".tag .danger")[1].click();
 assert.deepEqual([...submit()._editor.base],["volume"]);
 assert.equal(submit()._editor.items.length,0);
 panel.flow={type:"form",step_id:"custom",description_placeholders:info({icon:"temperature",primary_domains:["sensor"],
  titles:{temperature:"温度计"},catalog:[{id:"temperature",features:{},label:"温度",readonly:true}]}),data_schema:[make("category",["custom"])]};
 panel.render();
 assert(!root.querySelector(".tags .entity-row"));
 update(panel.editor.choose,"temperature");panel.editor.plus.click();
 assert.equal(tag("mode").value,"readonly");assert(tag("feedback"));assert(!tag("remote"));
 for(const path of ["strings.json","frontend/strings.json","translations/zh-Hans.json"]){
  const bundle=JSON.parse(fs.readFileSync(dir+"/"+path,"utf8"));
  for(const type of ["config","options"]){
    for(const step of ["add","edit_device"])assert.equal(bundle[type].step[step].data.icon,"键盘功能");
    assert.equal(bundle[type].step.remove.data.confirm,"确认删除此设备");
  }
 }
 console.log("PASS TV capabilities, same-device matching, preview, label edits, removal, order, single commands, AC capacity, standard controls");
}
async function testRemovalAndClose(){
 const view=w.document.createElement("dialtarokeyx1-settings-v"+version);
 w.document.body.append(view);
 const host=view.shadowRoot;
 const listing={type:"menu",step_id:"devices",flow_id:"a",description_placeholders:{selected_serial:sn},menu_options:{keyboard_0:"默认布局",keyboard_1:sn,add:"添加设备"}};
 const removal=()=>({type:"form",step_id:"remove",flow_id:"a",description_placeholders:{device:"灯"},data_schema:[{name:"confirm",type:"boolean",default:false}]});
 const calls=[];
 view._hass={user:{is_admin:true},states:{},callApi:async(method,url,data)=>{
   assert.equal(method,"POST");assert.equal(url,"config/config_entries/options/flow/a");
   calls.push(JSON.parse(JSON.stringify(data)));
   return {...listing};
 }};
 view.words=JSON.parse(fs.readFileSync(dir+"/frontend/strings.json","utf8"));
 const close=()=>[...host.querySelectorAll("header button")].find(b=>b.textContent.includes("关闭"));
 const save=()=>host.querySelector("button.save");
 const check=()=>host.querySelector("input[type=checkbox]");
 const tick=()=>new Promise(resolve=>setTimeout(resolve,0));
 view.flow=listing;view.render();assert(!close());
 assert.equal(host.querySelectorAll("header button").length,1);
 view.flow=removal();view.render();assert(save().disabled);
 host.querySelector("form").dispatchEvent(new w.Event("submit",{cancelable:true}));
 assert.equal(calls.length,0);
 host.querySelector("label").click();assert(!save().disabled);
 check().click();assert(save().disabled);save().click();assert.equal(calls.length,0);
 check().click();save().click();await tick();
 assert.deepEqual(calls.pop(),{_save_stay:true,confirm:true});
 assert.equal(view.flow.step_id,"devices");assert.equal(view.selected,sn);assert(!view.dirty);assert(!close());
 view.flow=removal();view.render();check().click();close().click();await tick();
 assert.deepEqual(calls.pop(),{_nav:"devices"});assert(!view.dirty);assert(!close());
 view.flow={type:"menu",step_id:"device",flow_id:"a",menu_options:["devices","remove"]};
 view.render();close().click();await tick();
 assert.deepEqual(calls.pop(),{next_step_id:"devices"});assert(!close());
 view.flow=removal();view.render();view._hass.callApi=async()=>{throw Error("error")};
 check().click();save().click();await tick();
 assert.equal(view.flow.step_id,"remove");assert.equal(view.error,"error");assert(close());
 console.log("PASS deletion gated by checkbox, success returns to selected keyboard, failure stays, close menu and form");
}
async function testDeviceFilter(){
 const view=w.document.createElement("dialtarokeyx1-settings-v"+version);
 w.document.body.append(view);
 const host=view.shadowRoot,select=()=>host.querySelector(".scope select");
 const choose=id=>{select().value=id;trigger(select())};
 const tick=()=>new Promise(done=>setTimeout(done,0));
 const states={"climate.one":reading("空调","cool"),"climate.two":reading("空调","heat"),"remote.ac":reading("遥控器","on")};
 const registry={devices:{bed:{name:"空调",area_id:"a"},other:{name:"空调",area_id:"b"},remote:{name:"遥控器"}},
   areas:{a:{name:"卧室"},b:{name:"客厅"}},entities:{"climate.one":{device_id:"bed"},"climate.two":{device_id:"other"},"remote.ac":{device_id:"remote"}}};
 const calls=[];
 let respond;
 view.words=panel.words;view.started=true;
 view._hass={user:{is_admin:true},states,callApi:async(method,url,data)=>{
   calls.push({...data});
   return new Promise((resolve,reject)=>{respond={resolve,reject}});
 }};
 const basic=()=>({type:"form",step_id:"add",flow_id:"a",data_schema:[
   {name:"name",default:"卧室空调"},make("icon",["climate","light"]),make("kind",["combined","standard"]),offer("entity",["climate","light"])]});
 view.flow=basic();view.render();
 const name=view.field("name");name.value="卧室新名称";
 view.hass={...view._hass,...registry};
 assert.equal(name,view.field("name"));
 choose("bed");assert.equal(select().selectedOptions[0].textContent,"卧室 · 空调");
 const post=()=>host.querySelector("button.save").click();
 post();assert(view.busy);assert.equal(select().value,"bed");assert.equal(calls[0]._scope,"bed");
 assert.equal(calls[0].name,"卧室新名称");
 respond.reject(Error("offline"));await tick();
 assert.equal(select().value,"bed");assert.equal(view.field("name").value,"卧室新名称");
 post();
 const mapping={flow_id:"a",type:"form",step_id:"mapping",description_placeholders:{kind:"climate",device_scope:"bed"},
   data_schema:[offer("state_entity",["climate"])]};
 respond.resolve(mapping);await tick();
 assert.equal(select().value,"bed");
 const source=view.field("state_entity");
 for(const all of [false,true])assert.deepEqual(Array.from(view.candidates(source,"",all),x=>x.r.id),["climate.one"]);
 source.pick("climate.one");choose("other");
 assert.equal(source.resolve(),"climate.one"); // Changing a filter must not rewrite a binding.
 host.querySelector(".check").click();assert(calls.at(-1)._preview);assert.equal(calls.at(-1)._scope,"other");
 respond.resolve({...mapping,description_placeholders:{kind:"climate",device_scope:"other"},errors:{base:"invalid_mapping"}});
 await tick();assert.equal(select().value,"other");
 choose("");post();assert.equal(calls.at(-1)._scope,"");
 respond.resolve(basic());await tick();assert.equal(select().value,"");
 const change=(k,v)=>{view.field(k).value=v;trigger(view.field(k))};
 change("kind","standard");choose("bed");view.field("entity").pick("climate.one");
 choose("other");assert.equal(view.field("entity").value,"");
 view.field("entity").value="climate.one";post();assert(!view.busy);assert(view.field("entity").validationMessage);
 view.field("entity").pick("climate.two");change("icon","light");assert.equal(view.field("entity").value,"");
 for(const [info,expected] of [[{scope_entities:'["climate.one"]'},"bed"],[{scope_entities:'["climate.one","climate.two"]'},""],
   [{device_scope:"",scope_entities:'["climate.one"]'},""],[{device_scope:"offline"},"offline"],[{device_scope:"remote"},"remote"]]){
   view.flow={...basic(),step_id:"edit_device",description_placeholders:info};view.render();
   assert.equal(select().value,expected);
 }
 const original=w.confirm;w.confirm=()=>false;
 view.flow={...basic(),step_id:"edit_device",description_placeholders:{original_entity:"climate.one",original_icon:"climate"}};
 view.render();post();assert(!view.busy);w.confirm=original;
 view.remove();
 console.log("PASS device filter across actual submissions, retry, late registry, scoped results, sources and cancelled switch");
}
testTags().then(testDeviceFilter).then(testRemovalAndClose).catch(err=>{console.error(err);process.exitCode=1;});
