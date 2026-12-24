(function(root) {
  const api = {orderedCaptures: rows => [...rows].sort((a,b)=>a.sequence-b.sequence)};
  if (typeof module !== 'undefined') module.exports=api;
  else root.NuulQueue=api;
})(typeof self === 'undefined' ? {} : self);
