const {JSDOM}=require('jsdom'),fs=require('node:fs'),assert=require('node:assert/strict');
const {window:w}=new JSDOM('<html></html>',{runScripts:'outside-only',url:'http://localhost/'});
const dir=require('node:path').join(__dirname,'../custom_components/c5_keyboard');
const version=fs.readFileSync(dir+'/panel.py','utf8').match(/panel-v(\d+)\.js/)[1];
w.eval(fs.readFileSync(dir+'/frontend/panel-v'+version+'.js','utf8'));
const panel=w.document.createElement('dialtarokeyx1-settings-v'+version);
panel._hass={user:{is_admin:true},states:{'climate.ac':{attributes:{friendly_name:'ac'}}}};
const root=panel.shadowRoot;
let sent;
panel.submit=d=>{sent=d};
const submit=()=>{sent=null;root.querySelector("form").dispatchEvent(new w.Event('submit',{cancelable:true}));return sent};
const field=k=>panel.inputs.find(([f])=>f.name===k)[1];
const make=(name,values)=>({name,default:values[0],selector:{select:{options:values.map(value=>({value,label:value}))}}});
const icons="空调 灯光 音箱 窗帘 风扇 智能开关 插座 电视 门锁 扫地机器人 加湿器 温度计".split(' ');
const inputs=[make("icon",icons),make("kind",["standard","combined"]),{name:"entity",selector:{entity:{domain:["climate"]}}}];
const change=(k,v)=>{field(k).value=v;field(k).dispatchEvent(new w.Event("change"))};
const check=next=>{assert.equal(root.querySelectorAll("form button.save").length,1);assert.equal(root.querySelector("button.save").textContent,next?"下一步配置":"保存设置");assert.equal(submit()._save_stay,!next)};
for(const step_id of ["add","edit_device"]){
 panel.flow={type:"form",step_id,data_schema:inputs};panel.render();
 assert.equal(field('icon').options.length,12);
 for(const label of icons){
  change('icon',label);assert.deepEqual([...field('kind').options].map(o=>o.textContent),["标准"+label,"组合"+label]);
  change('kind','combined');assert.equal(field('entity').parentElement.hidden,true);check(true);assert(!('entity' in sent));
  change('kind','standard');assert.equal(field('entity').parentElement.hidden,false);field('entity').value='ac';check(false);assert.equal(sent.entity,'climate.ac');
 }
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
assert(!('temperature_up_command' in submit()));
assert(!('remote_device' in sent));
field("temperature_value").value="温度";trigger(field("temperature_value"),"input");key(field("temperature_value"),"ArrowDown");key(field("temperature_value"),"Enter");
assert.equal(field("temperature_value").resolve(),"number.ac1");
field("temperature_state").pick("sensor.extra");
assert.equal(field('temperature_attribute').value,'');
field("temperature_value").value="blah";trigger(field("temperature_value"),"input");assert.equal(submit(),null);
panel.flow={type:"form",step_id:"control",description_placeholders:{attributes:props,index:"1",count:"1"},data_schema:[
 make("mode",["buttons","remote","entity","readonly"]),offer("remote",["remote"]),attr("up_command"),attr("down_command"),
 offer("up","button"),offer("entity",["light"]),offer("feedback",["remote","sensor"]),attr("feedback_attribute")
]};panel.render();
change("mode","remote");field('remote').pick("remote.ac");change('up_command','play');
field('feedback').pick("remote.ac");change('feedback_attribute','ac.mode');
assert.equal(submit().up_command,'play');assert.equal(sent.feedback_attribute,'ac.mode');assert(!('up' in sent));
change("mode","entity");field("entity").pick("light.lamp");assert.equal(submit().entity,'light.lamp');assert(!('feedback' in sent));assert(!('remote' in sent));
change("mode","readonly");assert(!('entity' in submit()));assert.equal(sent.feedback,'remote.ac');
panel.flow={type:"form",step_id:"remote",data_schema:[{name:"mode_choices",default:"cool,heat"},{name:"initial_mode",default:"cool"}]};
panel.render();[...root.querySelectorAll('.choice-row button')].find(x=>x.textContent==='移除').click();assert.equal(field('initial_mode').value,"heat");
console.log('PASS room filtering, unique matching, positive/negative direction, properties, named commands, preview, mode changes, editable calibration');
