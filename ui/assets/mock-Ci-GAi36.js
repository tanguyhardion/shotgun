import{t as e}from"./index-ACew8jH2.js";var t={actions:[{kind:`READ`,group:`read`,target:`notes.md`,label:`READ  notes.md`,head:`READ (read-only)`,body:`path = notes.md`,mode:`info`,stats:``,fails:!1,lang:``},{kind:`GREP`,group:`read`,target:`revenue  (glob=**/*.md i=true)`,label:`GREP  revenue  (glob=**/*.md i=true)`,head:`GREP (read-only)`,body:`pattern = revenue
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
print(df.groupby("region")["amount"].sum())`,mode:`code`,stats:`3 lines`,fails:!1,lang:`python`},{kind:`DELETE`,group:`risky`,target:`old/draft.docx`,label:`DELETE  old/draft.docx`,head:`DELETE old/draft.docx  (moved to .sidecar/trash; undo-able)`,body:``,mode:`info`,stats:``,fails:!1,lang:``}],result:`### SIDECAR RESULTS (turn 1: 3/3 actions ran, all ok)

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

### END RESULTS: continue with the next @@ACTIONS block, or, if the task is done, reply to the user with a summary and no block.`},n=(t,n)=>e({event:t,data:n}),r=()=>new Date().toTimeString().slice(0,5),i=e=>new Promise(t=>setTimeout(t,e)),a=new URLSearchParams(location.search),o={name:`quarterly-report`,path:`C:\\Users\\me\\Documents\\quarterly-report`},s=t.actions,c=()=>({title:`Turn 8`,kind:`turn`,ok:!0,turn:8,text:t.result,time:r()}),l=(e,t,i)=>n(`output`,{title:e,kind:t,ok:!0,text:i,time:r()}),u={async init(){return a.has(`pending`)&&setTimeout(()=>u.load_text(`x`),50),a.has(`results`)&&setTimeout(()=>n(`output`,c()),50),{workspace:a.has(`nows`)?null:o,mode:0,back:0,watch:!0,theme:a.get(`theme`)||`light`}},async set_mode(){},async set_back(){},async set_watch(){},async set_theme(e){return e},async choose_workspace(){return o},async open_workspace(){},async read_clipboard(){n(`status`,{msg:`No @@ACTIONS block on the clipboard.`,kind:`idle`})},async load_text(){n(`pending`,{actions:s,turn:8}),n(`status`,{msg:`${s.length} actions to review. Run with Ctrl+Enter, or reject.`,kind:`ready`})},async run(){n(`running`,{turn:8});for(let e=0;e<s.length;e++)n(`progress`,{i:e}),n(`status`,{msg:`Running ${e+1}/${s.length}`,kind:`busy`}),await i(600);n(`output`,c()),n(`status`,{msg:`Done: results are on the clipboard. Paste them into the AI chat.`,kind:`ok`})},async reject(e){l(`Rejected`,`reject`,`### SIDECAR RESULTS (nothing ran)

The user REJECTED this action block.
User's feedback: `+e)},async undo(){l(`Undid turn 7`,`undo`,`### SIDECAR NOTE: the user undid turn 7.`)},async copy_instructions(){l(`Agent instructions v1a2b3c`,`instructions`,`### SIDECAR INSTRUCTIONS (v1a2b3c)`)},async copy_session(){l(`Session`,`prompt`,`### SIDECAR SESSION`)},async copy_map(){l(`Workspace map`,`context`,`### SIDECAR CONTEXT: workspace map`)},async copy_text(){},async pick_files(){return[{path:`C:\\Users\\me\\Downloads\\sales.xlsx`,name:`sales.xlsx`,inside:!1,exists:!0}]},async share_files(){}};export{u as api};