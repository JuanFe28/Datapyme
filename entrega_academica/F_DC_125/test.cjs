const fs=require("node:fs"),assert=require("node:assert/strict");
const src=fs.readFileSync(__dirname+'/modelo.html','utf8').split('<script>')[1].split('</script>')[0];
new Function(src);
const model=new Function(src.split('const el=')[0]+';return model')();
for(const [p,n,v,be,total,low,m] of [[45000,1,10000,26,-9270000,9270000,null],[60000,3,10000,18,-300000,3450000,null],[75000,5,10000,14,13350000,2025000,6],[60000,2,10000,18,-4200000,4800000,null],[60000,3,15000,20,-1470000,3765000,null],[10000,0,10000,null,-12000000,12000000,null]]){
const x=model(p,n,v,900000,1200000);
assert.deepEqual([x.be,x.balance,x.low,x.recovery],[be,total,low,m]);for(let i=0;i<13;i++)assert.equal(x.flow[i][5],-1200000+i*(i+1)/2*n*(p-v)-i*900000)}
const comparison=model(60000,3,10000,720000,1200000);
assert.deepEqual([comparison.be,comparison.balance,comparison.low,comparison.recovery],[15,1860000,2580000,11]);
for(let i=0;i<13;i++)assert.equal(comparison.flow[i][5],-1200000+i*(i+1)/2*150000-i*720000);
console.log("7 casos correctos, 91 saldos cotejados")
