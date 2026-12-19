import{t as e}from"./index-tnvDoN4Q.js";var t={actions:[{kind:`READ`,group:`read`,target:`notes.md`,label:`READ  notes.md`,head:`READ (read-only)`,body:`path = notes.md`,mode:`info`,stats:``,fails:!1,lang:``},{kind:`TODO`,group:`read`,target:`Write the Q3 summary and export it to PDF`,label:`TODO  1/4 done`,head:`TASK LIST: Write the Q3 summary and export it to PDF`,body:`[x] Read notes.md and the sales workbook
[>] Write summary.md
[ ] Fix the revenue formula in build.py
[ ] Export the report to PDF through Word`,mode:`todo`,stats:`1/4 done`,fails:!1,lang:``},{kind:`GREP`,group:`read`,target:`revenue  (glob=**/*.md i=true)`,label:`GREP  revenue  (glob=**/*.md i=true)`,head:`GREP (read-only)`,body:`pattern = revenue
glob = **/*.md
i = true`,mode:`info`,stats:``,fails:!1,lang:``},{kind:`EDIT`,group:`change`,target:`build.py`,label:`EDIT  build.py`,head:`EDIT build.py: 1 replacement(s)`,body:`--- a/build.py
+++ b/build.py
@@ -2,6 +2,7 @@
 
 def main():
-    data = json.load(open('data.json'))
-    print(len(data))
+    with open('data.json', encoding='utf-8') as f:
+        data = json.load(f)
+    print(f"{len(data)} rows")
 
 if __name__ == '__main__':`,mode:`diff`,stats:`+3 −2`,fails:!1,lang:``},{kind:`WRITE`,group:`change`,target:`summary.md`,label:`WRITE  summary.md`,head:`CREATE summary.md`,body:`# Q3 summary

- Revenue up 12%
- Churn flat
`,mode:`create`,stats:`+4`,fails:!1,lang:``},{kind:`EDIT`,group:`change`,target:`missing.txt`,label:`EDIT  missing.txt`,head:`EDIT missing.txt`,body:`WILL FAIL: not found: missing.txt`,mode:`fail`,stats:``,fails:!0,lang:``},{kind:`PY`,group:`risky`,target:`import pandas as pd`,label:`PY  import pandas as pd`,head:`RUN Python in the workspace (timeout 60)`,body:`import pandas as pd
df = pd.read_excel("sales.xlsx")
print(df.groupby("region")["amount"].sum())`,mode:`code`,stats:`3 lines`,fails:!1,lang:`python`},{kind:`DELETE`,group:`risky`,target:`old/draft.docx`,label:`DELETE  old/draft.docx`,head:`DELETE old/draft.docx  (moved to .shotgun/trash; undo-able)`,body:``,mode:`info`,stats:``,fails:!1,lang:``}],result:`### SHOTGUN RESULTS (turn 1: 3/3 actions ran, all ok)

[1] READ  notes.md  -> ok
text (utf-8, CRLF); 9 lines; showing 1-9
     1	# Q3 notes
     2	
     3	Revenue grew 12%.
     4	Churn was flat.
     5	Hiring: 3 engineers.
     6	
     7	## Risks
     8	- Supplier delays
     9	

[2] LIST  .  (depth=2)  -> ok
./
build.py  (133 B)
notes.md  (103 B)

[3] EDIT  build.py  -> ok
OK, 1 replacement(s) in build.py
--- a/build.py
+++ b/build.py
@@ -3,5 +3,5 @@
 def main():
     data = json.load(open('data.json'))
-    print(len(data))
+    print(len(data), 'rows')
 
 if __name__ == '__main__':

### END RESULTS: continue with the next @@ACTIONS block, or, if the task is done, reply to the user with a summary and no block.`,ask:[{kind:`ASK`,group:`read`,target:`Which file should the summary use as its template?`,label:`ASK  Which file should the summary use as its template?`,head:`QUESTION: Which file should the summary use as its template?`,body:`report_2025.docx
report_2024.docx
A blank document`,mode:`ask`,stats:``,fails:!1,lang:``,question:`Which file should the summary use as its template?`,options:[`report_2025.docx`,`report_2024.docx`,`A blank document`],multi:!1},{kind:`ASK`,group:`read`,target:`Which sections should the summary include?`,label:`ASK  Which sections should the summary include?`,head:`QUESTION (several answers allowed): Which sections should the summary include?`,body:`Revenue by region
Churn
Hiring
Risks`,mode:`ask`,stats:`several answers`,fails:!1,lang:``,question:`Which sections should the summary include?`,options:[`Revenue by region`,`Churn`,`Hiring`,`Risks`],multi:!0},{kind:`READ`,group:`read`,target:`notes.md`,label:`READ  notes.md`,head:`READ (read-only)`,body:`path = notes.md`,mode:`info`,stats:``,fails:!1,lang:``}],plan:[{kind:`PLAN`,group:`read`,target:`Move the Q3 report to the new template`,label:`PLAN  Move the Q3 report to the new template`,head:`PLAN: Move the Q3 report to the new template`,body:"## What changes\n1. Copy `report_2025.docx` to `report_q3.docx` and fill it from **notes.md**\n2. Rebuild the revenue chart with matplotlib and insert it on page 2\n3. Export `report_q3.docx` to PDF through Word\n## What stays\n- The original report and the sales workbook are not touched",mode:`plan`,stats:`6 lines`,fails:!1,lang:``},{kind:`TODO`,group:`read`,target:`Move the Q3 report to the new template`,label:`TODO  0/3 done`,head:`TASK LIST: Move the Q3 report to the new template`,body:`[ ] Fill report_q3.docx from notes.md
[ ] Rebuild the revenue chart
[ ] Export to PDF`,mode:`todo`,stats:`0/3 done`,fails:!1,lang:``}],mail:[{kind:`MAIL`,group:`read`,target:`inbox  (unread=true since=7d)`,label:`MAIL  inbox  (unread=true since=7d)`,head:`MAIL (read-only)`,body:`unread = true
since = 7d`,mode:`info`,stats:``,fails:!1,lang:``,flags:[],notes:[]},{kind:`CALENDAR`,group:`read`,target:`today to +7d`,label:`CALENDAR  today to +7d`,head:`CALENDAR (read-only)`,body:`from = today
to = +7d`,mode:`info`,stats:``,fails:!1,lang:``,flags:[],notes:[]},{kind:`MAIL`,group:`change`,target:`41e24590  (save=mail/q3)`,label:`MAIL  41e24590  (save=mail/q3)`,head:`MAIL 41e24590: read it and save its attachments into mail/q3`,body:`id = 41e24590
save = mail/q3`,mode:`info`,stats:``,fails:!1,lang:``,flags:[],notes:[]},{kind:`DRAFT`,group:`change`,target:`reply all 41e24590`,label:`DRAFT  reply all 41e24590`,head:`DRAFT saved to Outlook's Drafts, never sent`,body:`reply all = 41e24590  (Q3 figures)
cc = bob@corp.com

Hi Alice,

Thanks, the figures look right. I'll send the deck on Friday.

Best,
Sam`,mode:`mail`,stats:``,fails:!1,lang:``,flags:[],notes:[]}]},n=(t,n)=>e({event:t,data:n}),r=()=>new Date().toTimeString().slice(0,5),i=e=>new Promise(t=>setTimeout(t,e)),a=new URLSearchParams(location.search),o=(e,t,n)=>({value:e,default:e,min:t,max:n}),s={history:184320,snapshots:0xc00000,out:2097152,trash:4194304},c={max_output_chars:o(12e3,1e3,1e5),max_total_chars:o(6e4,5e3,4e5),memory_chars:o(8e3,500,5e4),default_timeout:o(120,5,3600),max_timeout:o(1800,30,14400),snapshot_limit_mb:o(200,10,5e3),read_limit:o(400,50,5e3)},l={name:`quarterly-report`,path:`C:\\Users\\me\\Documents\\quarterly-report`},u=a.get(`pending`),d=u===`ask`?t.ask:u===`plan`?t.plan:u===`mail`?t.mail:t.actions,f=a.has(`flags`)?d.map(e=>e.mode===`code`?{...e,flags:[`line 2: a path outside the workspace: C:\\Users\\me\\Desktop`,`line 5: deletes files (Remove-Item)`]}:e):d,p=[{id:`server`,label:`PY  import http.server`,running:!0,status:`running for 4m 12s (pid 8812)`},{id:`bg1`,label:`PS  Get-ChildItem -Recurse`,running:!1,status:`exited with code 0 after 38s`}],m=a.has(`pictures`)?[{name:`page1.png`,path:`C:\\Users\\me\\Documents\\quarterly-report\\out\\page1.png`}]:[],h=()=>({title:`Turn 8`,kind:`turn`,ok:!0,turn:8,text:t.result,time:r(),pictures:m}),g=(e,t,i)=>n(`output`,{title:e,kind:t,ok:!0,text:i,time:r()}),_=(e,t,n,r=[])=>({turn:e,time:t,summary:`${n.length}/${n.length} actions ran, all ok`,actions:n,changed:r}),v=(e,t)=>`${new Date(Date.now()-e*864e5).toLocaleDateString(`sv-SE`)} ${t}`,y=[{id:6,current:!0,title:`Write the Q3 summary and export it to PDF`,named:`ai`,started:v(0,`09:12`),ended:v(0,`09:40`),changed:[`summary.md`],turns:[_(7,v(0,`09:12`),[[`READ  notes.md`,`ok`],[`LIST  .`,`ok`]]),_(8,v(0,`09:40`),[[`WRITE  summary.md`,`ok`]],[`summary.md`])]},{id:3,current:!1,title:`Clean up the exports folder`,named:`message`,started:v(1,`14:20`),ended:v(1,`14:35`),changed:[`exports/old.csv`],turns:[_(4,v(1,`14:20`),[[`DELETE  exports/old.csv`,`ok`]],[`exports/old.csv`])]},{id:0,current:!1,title:`Fix the revenue formula`,named:``,started:v(9,`16:02`),ended:v(9,`16:30`),changed:[`build.py`,`sales.xlsx`],turns:[_(5,v(9,`16:02`),[[`EDIT  build.py`,`FAILED`],[`PY  import openpyxl`,`SKIPPED`]]),_(6,v(9,`16:30`),[[`PY  import openpyxl`,`ok`]],[`build.py`,`sales.xlsx`])]}],b=()=>{let e=y[0];return{id:e.id,title:e.title,named:e.named,started:e.started,turns:e.turns.length}},x={async init(){a.has(`pending`)&&setTimeout(()=>x.load_text(`x`),50),a.has(`results`)&&setTimeout(()=>n(`output`,h()),50);let e=a.has(`nows`)?void 0:{goal:`Write the Q3 summary and export it to PDF`,items:[{text:`Read notes.md and the sales workbook`,state:`done`},{text:`Write summary.md`,state:`doing`},{text:`Fix the revenue formula in build.py`,state:`todo`},{text:`Export the report to PDF through Word`,state:`todo`}]};return{version:`0.4.0`,workspace:a.has(`nows`)?null:l,mode:0,back:0,flagged:1,watch:!0,todo:e,procs:a.has(`procs`)?p:[],theme:a.get(`theme`)||localStorage.getItem(`mock-theme`)||`light`,themePref:`system`,chatRestore:!0,chatForward:!0,sound:!0,outlook:!1,chat:{url:``,open:!1},chatNow:b()}},async set_mode(){},async set_back(){},async set_flagged(){},async set_watch(){},async set_theme(e){let t=e===`system`?`light`:e;return localStorage.setItem(`mock-theme`,t),t},async set_chat_url(e){return/\./.test(e)?{url:e,open:!1}:{url:``,open:!1,error:`That isn't a web address.`}},async set_chat_restore(){},async set_chat_forward(){},async set_sound(){},async set_outlook(){},async script_tools(){return await new Promise(e=>setTimeout(e,600)),{python:{chosen:``,using:`C:\\Python312\\python.exe`,found:[{path:`C:\\Python312\\python.exe`,version:`3.12.4`},{path:`C:\\Program Files\\Python313\\python.exe`,version:`3.13.1`}]},powershell:{chosen:``,using:`powershell`,found:[{value:`powershell`,version:`5.1.22621.4391`},{value:`pwsh`,version:`7.4.6`}]}}},async set_python(e){return e.endsWith(`.exe`)||!e?{path:e,version:`3.12.4`}:{error:`That isn't a Python 3 that runs.`}},async set_powershell(e){return!e||/pwsh|powershell/.test(e)?{value:e||`powershell`,version:`7.4.6`}:{error:`That isn't a PowerShell that runs.`}},async limits(){return c},async set_limit(e,t){let n=c[e],r=Number(String(t).replace(/[ ,]/g,``));return Number.isInteger(r)?r<n.min||r>n.max?{error:`Between ${n.min.toLocaleString()} and ${n.max.toLocaleString()}.`}:c={...c,[e]:{...n,value:r}}:{error:`Enter a whole number.`}},async data_usage(){return s},async clear_data(e){return s={...s,[e]:0}},async reset_limits(){return c=Object.fromEntries(Object.entries(c).map(([e,t])=>[e,{...t,value:t.default}]))},async pick_program(){return`D:\\tools\\python\\python.exe`},async choose_workspace(){return l},async open_workspace(){},async read_clipboard(){n(`status`,{msg:`No @@ACTIONS block on the clipboard.`,kind:`idle`})},async load_text(){n(`pending`,{actions:f,turn:8}),n(`status`,{msg:`${f.length} actions to review. Run with Ctrl+Enter, or reject.`,kind:`ready`})},async stop_process(e){n(`procs`,p.map(t=>t.id===e?{...t,running:!1,status:`stopped by the user after 4m 30s`}:t))},async run(){n(`running`,{turn:8});for(let e=0;e<f.length;e++)n(`progress`,{i:e}),n(`status`,{msg:`Running ${e+1}/${f.length}`,kind:`busy`}),await i(600);n(`output`,h()),n(`status`,{msg:`Done: results are on the clipboard. Paste them into the AI chat.`,kind:`ok`})},async reject(e){g(`Rejected`,`reject`,`### SHOTGUN RESULTS (nothing ran)

The user REJECTED this action block.
User's feedback: `+e)},async undo(){g(`Undid turn 7`,`undo`,`### SHOTGUN NOTE: the user undid turn 7.`)},async copy_instructions(){g(`Agent instructions v1a2b3c`,`instructions`,`### SHOTGUN INSTRUCTIONS (v1a2b3c)`)},async copy_session(){g(`Session`,`prompt`,`### SHOTGUN SESSION`)},async copy_handoff(){g(`Continue in new chat`,`handoff`,`### SHOTGUN SESSION`)},async chat_history(){return y},async current_chat(){return b()},async new_chat(){g(`Session`,`prompt`,`### SHOTGUN SESSION`)},async rename_chat(e,t){return y=y.map(n=>n.id===e?{...n,title:t.trim()||`Made-up title`,named:t.trim()?`user`:``}:n),n(`chatinfo`,b()),y},async search_history(e){return e.toLowerCase().includes(`revenue`)?[5,6]:[]},async history_turn(e){return e===5?null:{block:`@@ACTIONS
@@READ path="notes.md"
@@DONE`,results:t.result}},async resume_chat(){g(`Resume chat`,`handoff`,`### SHOTGUN SESSION`)},async copy_map(){g(`Workspace map`,`context`,`### SHOTGUN CONTEXT: workspace map`)},async copy_text(){},async copy_picture(){return!0},async pick_files(){return[{path:`C:\\Users\\me\\Downloads\\sales.xlsx`,name:`sales.xlsx`,inside:!1,exists:!0}]},async share_files(){},async open_chat(e){return{url:e||`https://chat.example.com`,open:!0}}};export{x as api};