// Generate the public feed using the same grouping rules and serializer as the offline UI.
// Only run project scripts. Input data enters the context through JSON.parse.
import {readFileSync} from 'node:fs';
import {runInNewContext} from 'node:vm';
const body=readFileSync(0,'utf8');
const scripts=['viewer','compare','experiments','records'];
const code=scripts.map(name=>readFileSync(new URL(name+'.js',import.meta.url),'utf8')).join('\n');
const rows=runInNewContext(code+'\nexportRows(journal)',{
  document:{querySelector:selector=>selector==='#bench-data'?{textContent:body}:null}
});
if(!rows.length||new Set(rows.map(r=>r.link)).size!==rows.length)throw Error('Invalid experiment identifiers');
process.stdout.write(JSON.stringify(rows,null,2)+'\n');
