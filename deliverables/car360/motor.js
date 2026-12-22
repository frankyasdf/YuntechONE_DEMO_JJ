// Normalized stroke. Fixed 1/120 s steps keep the regulator stable at low FPS.
class Regulator {
  constructor(){this.x=0;this.v=0;this.goal=0}
  target(n){this.goal=Math.max(0,Math.min(1,n))}
  step(){
    const error=this.goal-this.x
    const force=100*error-20*this.v
    this.v=Math.max(-.68,Math.min(.68,this.v+Math.max(-4,Math.min(4,force))/120))
    this.x+=this.v/120
    if(this.x<=0||this.x>=1){this.x=Math.max(0,Math.min(1,this.x));this.v=0}
    if(Math.abs(this.x-this.goal)<.001&&Math.abs(this.v)<.01){this.x=this.goal;this.v=0}
    return this.x!==this.goal||this.v!==0
  }
}
if(typeof module!=='undefined')module.exports=Regulator
