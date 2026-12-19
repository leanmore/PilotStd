const fs=require('fs'),path=require('path'),cp=require('child_process');
let ts=null;
for(const cand of [process.env.INTENT_TS_PATH,path.join(__dirname,'..','web','node_modules','typescript','lib','typescript.js'),path.join(__dirname,'..','node_modules','typescript','lib','typescript.js')]){if(cand){try{ts=require(cand);break}catch(e){}}}
if(!ts){console.error('G-064: 需要 TypeScript 编译器（web/node_modules/typescript）；请先安装前端依赖或设置 INTENT_TS_PATH');process.exit(2)}
const ROOT=process.argv[2]||path.join(__dirname,'..');
const files=cp.execFileSync('git',['ls-files'],{cwd:ROOT,encoding:'utf8'}).trim().split(/\r?\n/).filter(f=>f.startsWith('web/src/')&&/\.(ts|vue|js)$/.test(f)&&!f.includes('.test.')&&!f.includes('/__tests__/'));
const KW=/兜底|降级|兼容|特例|fallback|degrad|compat/i;
const CFG=/(?:config|settings|\benabled\b|\benable_|\buse_|\ballow_|\bskip_|\bflag\b)/i;
const records=[];
function isNumericLiteralNode(n){
 if(!n)return false;
 if(ts.isNumericLiteral(n))return true;
 if(ts.isPrefixUnaryExpression(n)&&(n.operator===ts.SyntaxKind.MinusToken||n.operator===ts.SyntaxKind.PlusToken)&&ts.isNumericLiteral(n.operand))return true;
 return false;
}
function isNegated(n){
 if(!n)return false;
 if(ts.isPrefixUnaryExpression(n)&&n.operator===ts.SyntaxKind.ExclamationToken)return true;
 if(ts.isBinaryExpression(n)&&[ts.SyntaxKind.ExclamationEqualsToken,ts.SyntaxKind.ExclamationEqualsEqualsToken].includes(n.operatorToken.kind))return true;
 let found=false;
 ts.forEachChild(n,c=>{if(isNegated(c))found=true;});
 if(found)return true;
 return false;
}
function endsExit(stmt){
 if(!stmt)return false;
 if(ts.isReturnStatement(stmt)||ts.isThrowStatement(stmt))return true;
 if(ts.isBlock(stmt))return stmt.statements.length>0&&endsExit(stmt.statements[stmt.statements.length-1]);
 return false;
}
function scanText(text, rel, baseLine, suffix){
 let sf; try{sf=ts.createSourceFile(rel+suffix,text,ts.ScriptTarget.Latest,true,ts.ScriptKind.TS);}catch(e){return;}
 const commentsByLine=new Map();
 const scanner=ts.createScanner(ts.ScriptTarget.Latest,false,ts.LanguageVariant.Standard,text);
 let tok;
 while((tok=scanner.scan())!==ts.SyntaxKind.EndOfFileToken){
  if(tok===ts.SyntaxKind.SingleLineCommentTrivia||tok===ts.SyntaxKind.MultiLineCommentTrivia){
   const ln=sf.getLineAndCharacterOfPosition(scanner.getTokenPos()).line+1;
   const arr=commentsByLine.get(ln)||[]; arr.push(scanner.getTokenText()); commentsByLine.set(ln,arr);
  }
 }
 const lines=text.split(/\r?\n/);
 function attached(node){
  const startLine=sf.getLineAndCharacterOfPosition(node.getStart(sf)).line+1;
  let vals=[];
  const rawLine=lines[startLine-1]||'';
  const inline=/\s\/\/\s*(.+)$/.exec(rawLine); if(inline) vals.push(inline[1]);
  // 紧邻上方连续 // 注释（比 TS scanner 的 line map 更直接，兼容 .vue/内联注释）
  let y=startLine-1;
  while(y>=1&&/^\s*\/\//.test(lines[y-1]||'')){vals.unshift((lines[y-1]||'').replace(/^\s*\/\/\s?/,'')); y--;}
  let first=null;
  if(ts.isIfStatement(node)&&ts.isBlock(node.thenStatement)&&node.thenStatement.statements.length) first=node.thenStatement.statements[0];
  if(ts.isCatchClause(node)&&node.block.statements.length) first=node.block.statements[0];
  if(first) for(const r of ts.getLeadingCommentRanges(text,first.pos)||[]) vals.push(text.slice(r.pos,r.end));
  return vals;
 }
 function add(node,cats,kind,code){if(!cats.length)return; records.push({file:rel,line:baseLine+sf.getLineAndCharacterOfPosition(node.getStart(sf)).line+1,module:rel.split('/').slice(0,2).join('/'),categories:cats.join(','),kind:kind||'branch',code:(code||lines[sf.getLineAndCharacterOfPosition(node.getStart(sf)).line]||'').trim().slice(0,240),comment:[...new Set(attached(node))].join(' | '),lang:'web'});}
 function visit(node){
  let cats=[],kind='branch',code='';
  if(ts.isIfStatement(node)){
   const cond=node.expression.getText(sf);
   if(!node.elseStatement&&isNegated(node.expression)&&endsExit(node.thenStatement)){cats.push('guard'); kind=endsExit(node.thenStatement)&&ts.isThrowStatement(node.thenStatement)?'guard_raise':'guard_return';}
   if(attached(node).some(c=>KW.test(c)))cats.push('keyword_comment');
   if(CFG.test(cond)&&(cond.includes('.get(')||/(?:enabled|enable_|use_|allow_|skip_|flag|config|settings|import\.meta\.env)/i.test(cond)))cats.push('config_switch');
   add(node,cats,kind,lines[sf.getLineAndCharacterOfPosition(node.getStart(sf)).line].trim());
  }
  if(ts.isCatchClause(node)){
   const last=node.block.statements[node.block.statements.length-1];
   if(!(last&&ts.isThrowStatement(last))){cats.push('fallback_except'); kind='catch_clause';}
   if(attached(node).some(c=>KW.test(c)))cats.push('keyword_comment');
   add(node,cats,kind,lines[sf.getLineAndCharacterOfPosition(node.getStart(sf)).line].trim());
  }
  if(ts.isVariableDeclaration(node)&&ts.isIdentifier(node.name)&&/^_?[A-Z][A-Z0-9_]*$/.test(node.name.text)&&node.initializer&&isNumericLiteralNode(node.initializer)){
   add(node,['magic_constant'],'named_numeric_constant',node.getText(sf));
  }
  if(ts.isBinaryExpression(node)&&[ts.SyntaxKind.LessThanToken,ts.SyntaxKind.LessThanEqualsToken,ts.SyntaxKind.GreaterThanToken,ts.SyntaxKind.GreaterThanEqualsToken,ts.SyntaxKind.EqualsEqualsToken,ts.SyntaxKind.EqualsEqualsEqualsToken,ts.SyntaxKind.ExclamationEqualsToken,ts.SyntaxKind.ExclamationEqualsEqualsToken].includes(node.operatorToken.kind)){
   let nums=[]; for(const side of [node.left,node.right]) if(ts.isNumericLiteral(side)&&Math.abs(Number(side.text))>=3)nums.push(side.text);
   if(nums.length)add(node,['magic_threshold'],'inline_numeric_compare',node.getText(sf));
  }
  ts.forEachChild(node,visit);
 }
 visit(sf);
}
for(const rel of files){
 const full=path.join(ROOT,rel); const text=fs.readFileSync(full,'utf8');
 if(rel.endsWith('.vue')){
  const re=/<script\b[^>]*>([\s\S]*?)<\/script>/gi; let m,idx=0;
  while((m=re.exec(text))){const before=text.slice(0,m.index); const base=before.split(/\r?\n/).length-1 + (m[0].slice(0,m[0].indexOf('>')+1).match(/\n/g)||[]).length; scanText(m[1],rel,base,'.vue'+(idx++)+'.ts');}
 }else scanText(text,rel,0,'');
}
process.stdout.write(JSON.stringify(records));
