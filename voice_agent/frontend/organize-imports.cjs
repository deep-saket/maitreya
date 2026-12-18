// Use TypeScript's language service to keep page imports minimal after refactors.
const ts = require('typescript');
const fs = require('fs');
const path = require('path');
const files = fs.readdirSync('src',{recursive:true}).filter(f=>/\.tsx?$/.test(f)).map(f=>path.resolve('src',f));
const host={getScriptFileNames:()=>files,getScriptVersion:()=> '1',getScriptSnapshot:f=>fs.existsSync(f)?ts.ScriptSnapshot.fromString(fs.readFileSync(f,'utf8')):undefined,getCurrentDirectory:()=>process.cwd(),getCompilationSettings:()=>({jsx:ts.JsxEmit.ReactJSX,moduleResolution:ts.ModuleResolutionKind.Bundler,module:ts.ModuleKind.ESNext,target:ts.ScriptTarget.ES2022}),getDefaultLibFileName:o=>ts.getDefaultLibFilePath(o),fileExists:ts.sys.fileExists,readFile:ts.sys.readFile,readDirectory:ts.sys.readDirectory};
const service=ts.createLanguageService(host);
for(const file of files){const edits=service.organizeImports({type:'file',fileName:file},{},{});for(const edit of edits){let text=fs.readFileSync(edit.fileName,'utf8');for(const change of [...edit.textChanges].sort((a,b)=>b.span.start-a.span.start))text=text.slice(0,change.span.start)+change.newText+text.slice(change.span.start+change.span.length);fs.writeFileSync(edit.fileName,text);}}
