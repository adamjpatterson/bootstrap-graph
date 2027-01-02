/* Starting drafts use the same revision-bound operations as CLI/API callers. */
'use strict';
class StartingInputsEditor {
  constructor(api,changed){
    this.api=api;this.changed=changed;this.info=null;this.version=0;this.purposeDirty=false;this.baseline='';this.timer=null;
    for(const key of ['system','contract','graph']){
      const editor=document.getElementById('input-'+key);
      editor.addEventListener('input',()=>{this.version++;if(key==='graph'){this.purposeDirty=false;this.schedulePreview();}this.changed();});
      document.getElementById('import-'+key).onchange=async event=>{
        const file=event.target.files[0],version=this.version;if(!file)return;
        const text=await file.text();if(version!==this.version||editor.readOnly)return;
        editor.value=text;editor.dispatchEvent(new Event('input'));event.target.value='';
      };
    }
    document.getElementById('input-base').addEventListener('input',()=>{this.version++;this.changed();});
    document.getElementById('purpose').addEventListener('input',()=>{this.purposeDirty=true;this.version++;this.schedulePreview();this.changed();});
  }
  value(){return {system:document.getElementById('input-system').value,contract:document.getElementById('input-contract').value,graph:document.getElementById('input-graph').value,base_iri:document.getElementById('input-base').value};}
  dirty(){return this.info!=null&&(this.purposeDirty||JSON.stringify(this.value())!==this.baseline);}
  clear(){clearTimeout(this.timer);this.info=null;this.purposeDirty=false;this.version++;}
  load(info){
    clearTimeout(this.timer);this.info=info;this.version++;this.purposeDirty=false;
    for(const key of ['system','contract','graph'])document.getElementById('input-'+key).value=info.inputs[key];
    document.getElementById('input-base').value=info.inputs.base_iri;
    document.getElementById('purpose').value=info.purpose??'';
    this.baseline=JSON.stringify(this.value());
    document.getElementById('inputs-effect').textContent=info.effect;
    document.getElementById('input-revisions').textContent='Selected: '+(info.selected_revision??'Prepared files; versioned when applied')+'\nSaved revisions: '+info.revisions.join(', ');
    const buttons=document.getElementById('input-revision-buttons');buttons.replaceChildren();document.getElementById('input-revision-text').textContent='';
    for(const revision of info.revisions){
      const button=document.createElement('button');button.type='button';button.textContent=revision.slice(0,12)+'…';button.title=revision;
      button.onclick=async()=>{
        const version=this.version;
        try{const value=await this.api('inputs?revision='+encodeURIComponent(revision),undefined,info.home);if(version===this.version)document.getElementById('input-revision-text').textContent=JSON.stringify(value.inputs,null,2);}
        catch(error){if(version===this.version)document.getElementById('input-revision-text').textContent=error.message;}
      };buttons.append(button);
    }
    document.getElementById('input-tools').textContent=JSON.stringify(info.tools??[],null,2);
    document.getElementById('input-graph-preview').hidden=true;
    this.feedback(info);this.lock(false);
  }
  feedback(result){
    const success=this.info?.pending_changes ? 'Valid saved draft. '+(this.info.initialized?'Apply instructions before Start.':'Initialize to use it.') : 'Valid starting inputs.';
    document.getElementById('inputs-validation').textContent=result.valid?success:'Draft needs attention:\n'+Object.entries(result.errors).map(([key,value])=>key+': '+value).join('\n');
    document.getElementById('effective-base').textContent='Effective base: '+(result.effective_base??'Unavailable until Turtle is valid');
  }
  async synchronize(home){
    clearTimeout(this.timer);this.version++;
    const version=this.version,value=this.value(),purpose=document.getElementById('purpose').value;
    const result=await this.api('inputs/preview',{inputs:value,...(this.purposeDirty?{purpose}: {})},home);
    if(version!==this.version)throw Error('Starting inputs changed during validation; your draft was preserved.');
    if(this.purposeDirty){document.getElementById('input-graph').value=result.inputs.graph;document.getElementById('input-base').value=result.inputs.base_iri;this.purposeDirty=false;this.version++;}
    if(result.purpose!=null)document.getElementById('purpose').value=result.purpose;
    this.feedback(result);return result;
  }
  schedulePreview(){
    clearTimeout(this.timer);const version=this.version,home=this.info?.home;
    this.timer=setTimeout(async()=>{
      const value=this.value(),newPurpose=document.getElementById('purpose').value;
      try{
        const result=await this.api('inputs/preview',{inputs:value,...(this.purposeDirty?{purpose:newPurpose}:{})},home);
        if(version!==this.version)return;
        if(this.purposeDirty){document.getElementById('input-graph').value=result.inputs.graph;document.getElementById('input-base').value=result.inputs.base_iri;this.purposeDirty=false;this.version++;}
        document.getElementById('purpose').value=result.purpose??'';this.feedback(result);this.changed();
      }catch(error){if(version===this.version)document.getElementById('inputs-validation').textContent=error.message;}
    },450);
  }
  lock(locked){
    for(const key of ['system','contract','graph']){
      const editable=Boolean(this.info?.editable[key])&&!locked;
      document.getElementById('input-'+key).readOnly=!editable;
      document.getElementById(key+'-status').textContent=editable?'· editable':'· read-only';
      document.getElementById('import-'+key).disabled=!editable;
    }
    const purpose=document.getElementById('purpose');purpose.disabled=false;purpose.readOnly=locked||!this.info?.editable.purpose;
    document.getElementById('purpose-status').textContent=purpose.readOnly?'· read-only':'· editable';
    document.getElementById('input-base').readOnly=locked||!this.info?.editable.graph;
    for(const id of ['validate-inputs','save-inputs','apply-inputs','discard-inputs','reset-inputs','export-inputs','clone-inputs','preview-input-graph'])document.getElementById(id).disabled=locked||!this.info;
    document.getElementById('apply-inputs').hidden=!this.info?.initialized||this.info?.initialization_pending;
    if(this.info?.initialization_pending){
      for(const id of ['save-inputs','apply-inputs','reset-inputs','discard-inputs','clone-inputs'])document.getElementById(id).disabled=true;
      document.getElementById('inputs-validation').textContent='Initialization is incomplete. Choose Initialize instance to recover the saved inputs.';
    }
  }
}
