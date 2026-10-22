"""Temporary native-WebMCP adapter for one small, local Scratch program."""
import base64
import io
import json
from pathlib import Path
import zipfile

from scratch_demo import CALL, PROBE, evidence

BUILD = 'pageguide_demo_build_move50'
RUN = 'pageguide_demo_run_move50'
EXPORT = 'pageguide_demo_export_project'


def verify_saved_program(document,sprite_name):
    """Check both linked commands and Scratch's serialized numeric input."""
    sprite=next(t for t in document['targets'] if not t['isStage'] and t['name']==sprite_name)
    blocks=sprite['blocks']
    hat=blocks['pageguide-demo-flag']
    move=blocks['pageguide-demo-move']
    value=move['inputs']['STEPS'][1]
    # SB3 usually inlines the math-number shadow as [4, "50"]. Some exports
    # retain a shadow-block ID instead; verify the value in either form.
    steps=value[1] if isinstance(value,list) and value[0]==4 else blocks[value]['fields']['NUM'][0]
    if (hat['opcode']!='event_whenflagclicked' or hat['next']!='pageguide-demo-move'
            or move['opcode']!='motion_movesteps' or move['parent']!='pageguide-demo-flag'
            or float(steps)!=50):
        raise RuntimeError('The saved sb3 archive does not contain the verified program.')
    return sprite

REGISTER = '''async names => {
    if(location.origin!=='https://scratch.mit.edu' || location.pathname!=='/projects/editor/')
      throw new Error('This adapter requires the Scratch editor.');
    // Scratch does not publish these tools. Find its active VM in the local
    // React tree; this experimental adapter is specific to the current editor.
    const seen=new Set();let vm;
    outer:for(const el of document.querySelectorAll('*')){
      const key=Object.keys(el).find(k=>k.startsWith('__reactFiber$')||k.startsWith('__reactInternalInstance$'));
      for(let f=key&&el[key],i=0;f&&i<20;f=f.return,i++){
        if(seen.has(f))continue;seen.add(f);
        if(f.memoizedProps?.vm?.runtime && f.memoizedProps.vm.editingTarget){vm=f.memoizedProps.vm;break outer;}
      }
    }
    if(!vm)throw new Error('The current Scratch editor does not expose the expected local VM.');
    const target=vm.editingTarget;
    if(target.isStage || Object.keys(target.blocks._blocks).length)
      throw new Error('Build demo only in an empty sprite workspace.');
    const ids={hat:'pageguide-demo-flag',move:'pageguide-demo-move',steps:'pageguide-demo-steps'};
    const api=document.modelContext||navigator.modelContext;
    const schema={type:'object',properties:{},additionalProperties:false};
    const register=async tool=>api.registerTool({...tool,execute:async(...args)=>{
      try{return await tool.execute(...args);}
      catch(error){return JSON.stringify({adapter:'local-pageguide-demo',error:String(error.message||error)});}
    }});
    const nativeTools=api.getTools ? await api.getTools() : await navigator.modelContextTesting.listTools();
    if(nativeTools.some(t=>names.includes(t.name)))throw new Error('A demo tool name is already registered.');
    await register({name:names[0],description:'LOCAL PAGEGUIDE TEST ADAPTER. Add when green flag clicked -> move 50 steps in an empty sprite workspace.',inputSchema:schema,
      execute:async()=>{
        if(vm.editingTarget!==target || Object.keys(target.blocks._blocks).length)
          throw new Error('The selected workspace is no longer empty.');
        target.blocks.createBlock({id:ids.hat,opcode:'event_whenflagclicked',inputs:{},fields:{},next:ids.move,parent:null,shadow:false,topLevel:true,x:100,y:100});
        target.blocks.createBlock({id:ids.move,opcode:'motion_movesteps',inputs:{STEPS:{name:'STEPS',block:ids.steps,shadow:ids.steps}},fields:{},next:null,parent:ids.hat,shadow:false,topLevel:false});
        target.blocks.createBlock({id:ids.steps,opcode:'math_number',inputs:{},fields:{NUM:{name:'NUM',value:'50'}},next:null,parent:ids.move,shadow:true,topLevel:false});
        vm.emitWorkspaceUpdate();
        return JSON.stringify({adapter:'local-pageguide-demo',sprite:target.getName(),program:['when green flag clicked','move 50 steps'],before:{x:target.x,y:target.y,direction:target.direction},ids});
      }});
    await register({name:names[1],description:'LOCAL PAGEGUIDE TEST ADAPTER. Start the demo with the Scratch green flag; report its observed position.',inputSchema:schema,
      execute:async()=>{
        if(target.blocks._blocks[ids.hat]?.next!==ids.move)throw new Error('The expected program is missing.');
        const before={x:target.x,y:target.y};
        // This is the actual Scratch VM operation used by the editor's green flag.
        vm.greenFlag();
        const deadline=performance.now()+4000;
        while(performance.now()<deadline && target.x===before.x && target.y===before.y)
          await new Promise(resolve=>setTimeout(resolve,25));
        return JSON.stringify({adapter:'local-pageguide-demo',before,after:{x:target.x,y:target.y},sprite:target.getName()});
      }});
    await register({name:names[2],description:'LOCAL PAGEGUIDE TEST ADAPTER. Export the local Scratch project as an sb3 archive; no upload or publishing.',inputSchema:schema,
      execute:async()=>{
        const blob=await vm.saveProjectSb3();
        const bytes=new Uint8Array(await blob.arrayBuffer());
        let binary='';for(let i=0;i<bytes.length;i+=8192)binary+=String.fromCharCode(...bytes.subarray(i,i+8192));
        return JSON.stringify({adapter:'local-pageguide-demo',base64:btoa(binary)});
      }});
    return {sprite:target.getName(),toolNames:names};
}'''


def call_json(page,name):
    value=page.evaluate(CALL,name)
    # The browser's early testing API returns JSON text; the modern API may
    # preserve the object or wrap it as MCP text content.
    if isinstance(value,str):
        value=json.loads(value)
    if isinstance(value,dict) and 'content' in value:
        value=json.loads(next(x['text'] for x in value['content'] if x.get('type')=='text'))
    if not isinstance(value,dict) or value.get('adapter')!='local-pageguide-demo':
        raise RuntimeError('Unexpected WebMCP adapter result.')
    if value.get('error'):
        raise RuntimeError('WebMCP coding adapter: '+value['error'])
    return value


def run_code_demo(browser):
    from playwright.sync_api import expect
    page=browser.page
    native=page.evaluate(PROBE)
    registered=page.evaluate(REGISTER,[BUILD,RUN,EXPORT])
    tools=page.evaluate(PROBE)
    if not all(any(t['name']==name for t in tools['tools']) for name in (BUILD,RUN,EXPORT)):
        raise RuntimeError('Native WebMCP did not register all coding tools.')
    built=call_json(page,BUILD)
    # Assert visible blocks in the main workspace, not matching flyout blocks.
    hat=page.locator('.blocklyWorkspace .blocklyBlockCanvas > g[data-id="pageguide-demo-flag"]')
    expect(hat).to_be_visible()
    move=hat.locator('g[data-id="pageguide-demo-move"]')
    expect(move).to_be_visible()
    if built['before']!={'x':0,'y':0,'direction':90}:
        raise RuntimeError('Expected the fresh demo sprite at (0,0), facing right.')
    program=evidence(browser,'Scratch program: flag then move 50 steps',
        'Adapter: temporary local PageGuide WebMCP coding tools, not native Scratch tools\n'
        f'Execution API: {tools["execution"]}\n'
        f'Native editor tools before injection: {len(native["tools"])}\n'
        'Verified: both connected blocks are visible in the actual workspace\n'
        'Program: when green flag clicked -> move 50 steps\n'
        'Sprite starts at x=0, y=0, direction=90.',
        target=hat,callout='Green flag runs move 50 steps',
        callout_style={'color':'orange','shape':'bend','corners':'round','size':'M'})
    ran=call_json(page,RUN)
    if ran['before']!={'x':0,'y':0} or ran['after']!={'x':50,'y':0}:
        raise RuntimeError('The actual sprite did not move from (0,0) to (50,0): '+str(ran))
    # Observe a matching rendered field in addition to the VM's tool result.
    x_input=page.get_by_label('x',exact=True)
    if x_input.count()!=1:
        x_input=page.locator('input[name="x"]')
    expect(x_input).to_have_value('50')
    final=evidence(browser,'Scratch cat moved 50 steps',
        'Adapter: temporary local PageGuide WebMCP coding tools, not native Scratch tools\n'
        f'Execution API: {tools["execution"]}\n'
        f'Tool: {RUN}\n'
        'Observed before: x=0, y=0\nObserved after: x=50, y=0\n'
        'Verified: real green flag execution and rendered sprite x field equals 50\n'
        'No login, upload or project publishing was performed.',
        target=x_input,callout='Result: the cat is now at x = 50',
        callout_style={'color':'green','shape':'straight','style':'box','corners':'sharp','size':'M'})
    exported=call_json(page,EXPORT)
    archive=base64.b64decode(exported['base64'],validate=True)
    with zipfile.ZipFile(io.BytesIO(archive)) as project:
        document=json.loads(project.read('project.json'))
    verify_saved_program(document,registered['sprite'])
    path=browser.output/'cat-move-50.sb3';path.write_bytes(archive)
    return dict(program=built['program'],native_editor_probe=native,
                execution_api=tools['execution'],before=ran['before'],after=ran['after'],
                program_evidence=program,final_evidence=final,project=str(path))
