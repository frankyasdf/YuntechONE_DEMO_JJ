const Regulator=require('./motor.js'), assert=require('assert')
for(const target of [1,.5,.2,0]){
 const m=new Regulator()
 m.target(1)
 for(let i=0;i<90;i++)m.step()
 assert(m.x>.3&&m.x<.6)
 m.target(target)
 for(let i=0;i<450;i++){m.step();assert(m.x>=0&&m.x<=1)}
 assert.equal(m.x,target)
}
console.log('limits, partial stroke, reversal passed')
