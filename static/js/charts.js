(function () {
  var GREEN="#4EDEA3", RED="#F87171", GREY="#86948A";
  function layout(extra) {
    var base={margin:{l:55,r:18,t:18,b:42},paper_bgcolor:"#161D19",plot_bgcolor:"#161D19",
      font:{family:"Instrument Sans,system-ui,sans-serif",size:12,color:"#BBCABF"},
      xaxis:{gridcolor:"#2F3632",linecolor:"#3C4A42",tickfont:{color:"#BBCABF"}},
      yaxis:{gridcolor:"#2F3632",linecolor:"#3C4A42",tickfont:{color:"#BBCABF"}},
      legend:{orientation:"h",y:-0.2}};
    Object.keys(extra||{}).forEach(function(k){base[k]=extra[k];}); return base;
  }
  function draw(id,traces,lay) {
    var el=document.getElementById(id);
    if(el) Plotly.newPlot(el,traces,lay,{responsive:true,displayModeBar:false});
  }
  function getJSON(url){return fetch(url).then(function(r){if(!r.ok)throw Error(url);return r.json();});}
  function dashboard(){
    getJSON("/api/history").then(function(d){
      var f=d.forecast, dates=d.history.dates, prices=d.history.prices;
      var fx=[dates[dates.length-1]].concat(f.map(function(x){return x.date;}));
      var last=prices[prices.length-1], fy=[last].concat(f.map(function(x){return x.price;}));
      var lo=[last].concat(f.map(function(x){return x.lower;})), hi=[last].concat(f.map(function(x){return x.upper;}));
      draw("history-chart",[
        {x:fx.concat(fx.slice().reverse()),y:hi.concat(lo.slice().reverse()),fill:"toself",mode:"lines",fillcolor:"rgba(248,113,113,.16)",line:{width:0},hoverinfo:"skip",showlegend:false},
        {x:dates,y:prices,name:"Historical",mode:"lines",line:{color:GREEN,width:2.5}},
        {x:fx,y:fy,name:"Forecast",mode:"lines+markers",line:{color:RED,width:2.5,dash:"dash"},marker:{size:6}}
      ],layout({yaxis:{title:"₱ per kg",gridcolor:"#2F3632"},xaxis:{gridcolor:"#2F3632",range:[rangeStart(dates,"5Y"),fx[fx.length-1]]}}));
      var box=document.getElementById("history-chart"), lastDate=new Date(dates[dates.length-1]);
      function rangeStart(ds,r){
        if(r==="All")return ds[0];
        var dt=new Date(ds[ds.length-1]);dt.setFullYear(dt.getFullYear()-Number(r.slice(0,-1)));
        return dt.toISOString().slice(0,10);
      }
      function setRange(r){
        Plotly.relayout(box,{"xaxis.range":[rangeStart(dates,r),fx[fx.length-1]]});
        document.querySelectorAll("[data-range]").forEach(function(b){b.classList.toggle("active",b.dataset.range===r);});
      }
      document.querySelectorAll("[data-range]").forEach(function(b){b.addEventListener("click",function(){setRange(b.dataset.range);});});
      setRange("5Y");
    });
    getJSON("/api/volatility").then(function(v){
      draw("vol-chart",[
        {x:v.dates,y:v.values,name:"Volatility",mode:"lines",line:{color:GREEN,width:2}},
        {x:[v.dates[0],v.dates[v.dates.length-1]],y:[v.threshold,v.threshold],name:"Alert level",mode:"lines",line:{color:RED,width:1.5,dash:"dot"}}
      ],layout({yaxis:{title:"₱ per kg",gridcolor:"#2F3632"}}));
    });
    getJSON("/api/seasonal").then(function(s){
      function pair(id,now,avg){draw(id,[
        {x:s.dates,y:avg,name:"5-year average",mode:"lines",line:{color:GREY,width:2,dash:"dash"}},
        {x:s.dates,y:now,name:"Current",mode:"lines",line:{color:GREEN,width:2}}
      ],layout({yaxis:{title:"₱ per kg",gridcolor:"#2F3632"}}));}
      pair("seasonal-price-chart",s.price,s.price_avg);pair("seasonal-vol-chart",s.vol,s.vol_avg);
    });
  }
  if(document.body.getAttribute("data-page")==="dashboard") dashboard();
})();