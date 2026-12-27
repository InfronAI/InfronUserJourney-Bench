// Exercise the exported HTML in isolation, including switching views/batches.
import {readFileSync} from "node:fs";
import {runInNewContext} from "node:vm";
const html=readFileSync(process.argv[2],"utf8");
const data=html.split('id="reportData">')[1].split('</script>')[0];
const code=html.split('<script>')[1].split('</script>')[0];
const views=['process','analytics','compare','explorer','findings'];
const results={};
for (const id of views) {
  const els=new Map();
  const mock=()=>({addEventListener(key,fn){this[key]=fn}});
  const document={...mock(),getElementById(k){if(!els.has(k))els.set(k,mock());return els.get(k)},querySelectorAll(){return []}};
  const el=k=>document.getElementById(k);
  el('reportData').textContent=data;
  runInNewContext(code,{document,location:{hash:'#'+id}});
  const text=k=>el(k).innerHTML?.replace(/<[^>]+>/g,' ').replace(/\s+/g,' ').trim();
  results[id]=text("view-"+id);
  results.hero=text('heroKpis');
  if (id==='explorer') results.explorer=text("scenarioDetail");
  for (const b of JSON.parse(data).batches) {
    el('batchSelect').change({target:{value:b.batch_id}});
    if(id==='process')results[b.batch_id]=text('heroKpis');
  }
}
console.log(JSON.stringify(results));
