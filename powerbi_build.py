"""Write a portable Power BI Project from reconciled SQLite results."""
import base64
import csv
import gzip
import hashlib
import io
import json
from pathlib import Path

SCHEMA = "https://developer.microsoft.com/json-schemas/fabric"
REPORT_SCHEMA = SCHEMA + "/item/report/definition/"
FACT = "销售"
VIP = "高价值客户"


def save(path, obj):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False)+"\n", encoding="utf-8", newline="\n")


def key(text):
    return hashlib.sha256(text.encode()).hexdigest()[:20]


def model_table(db, name, sql, columns, measures):
    # Use a compressed CSV inside M so colleagues can refresh without local absolute paths.
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n")
    writer.writerow([field for field, typ in columns])
    writer.writerows(db.execute(sql))
    binary = gzip.compress(buffer.getvalue().encode(), mtime=0)
    data = base64.b64encode(binary).decode()
    chunks = [data[i:i+12000] for i in range(0,len(data),12000)]
    m_type = {"string":"type text","int64":"Int64.Type"}
    pairs = ", ".join('{"'+field+'", '+m_type[typ]+'}' for field,typ in columns)
    expression = ["let", "    Encoded = Text.Combine({", *[
        '        "'+s+'"'+(',' if i<len(chunks)-1 else '') for i,s in enumerate(chunks)
    ], "    }),",'    Content = Binary.Decompress(Binary.FromText(Encoded, BinaryEncoding.Base64), Compression.GZip),',
        '    Source = Csv.Document(Content, [Delimiter=",", Encoding=65001, QuoteStyle=QuoteStyle.Csv]),',
        '    Headers = Table.PromoteHeaders(Source),',
        '    Typed = Table.TransformColumnTypes(Headers, {' + pairs + '}, "en-US")',
        'in','    Typed']
    return {"name":name, "columns":[{"name":f,"dataType":t,"sourceColumn":f,"summarizeBy":"none"}
                                       for f,t in columns],
            "partitions":[{"name":name,"mode":"import","source":{"type":"m","expression":expression}}],
            "measures":[{"name":n,"expression":e,"formatString":fmt} for n,e,fmt in measures]}


def generate(db, root):
    out = root/"powerbi"
    report = out/"Retail.Report"
    definition = report/"definition"
    semantic = out/"Retail.SemanticModel"
    save(out/"Retail.pbip",{"$schema":SCHEMA+"/pbip/pbipProperties/1.0.0/schema.json",
                           "version":"1.0","artifacts":[{"report":{"path":"Retail.Report"}}],
                           "settings":{"enableAutoRecovery":True}})
    save(report/"definition.pbir",{"$schema":SCHEMA+"/item/report/definitionProperties/2.0.0/schema.json",
                                   "version":"4.0","datasetReference":{"byPath":{"path":"../Retail.SemanticModel"}}})
    save(semantic/"definition.pbism",{"version":"1.0","settings":{}})
    money='"$"#,0.00'
    fact_measures=[
        ("GMV","DIVIDE(SUM('销售'[标价金额分]),100)",money),
        ("订单数","DISTINCTCOUNT('销售'[订单号])","#,0"),
        ("客户数","DISTINCTCOUNT('销售'[客户编号])","#,0"),
        ("客单价","DIVIDE([GMV],[订单数])",money),
        ("复购人数","COUNTROWS(FILTER(VALUES('销售'[客户编号]),CALCULATE([订单数]) >= 2)) + 0","#,0"),
        ("复购率","DIVIDE([复购人数],[客户数])","0.00%"),
        ("品类贡献率","DIVIDE([GMV],CALCULATE([GMV],ALLSELECTED('销售'[品类])))","0.0%"),
        ("估算毛利","DIVIDE(SUM('销售'[标价金额分])-SUM('销售'[成本分]),100)",money)]
    fact = model_table(db,FACT,"""SELECT l.order_id,l.customer_id,substr(l.order_date,1,7),
         substr(l.order_date,1,4),l.category,l.channel,r.segment,l.gmv_cents,l.cost_cents
         FROM order_line l JOIN customer_rfm r USING(customer_id) ORDER BY l.order_id,l.line_no""",
         [("订单号","int64"),("客户编号","int64"),("月份","string"),("年份","string"),("品类","string"),
          ("渠道","string"),("全期客群","string"),("标价金额分","int64"),("成本分","int64")],fact_measures)
    vip_measures=[("名单人数","COUNTROWS('高价值客户')","#,0"),
                  ("累计购买额","DIVIDE(SUM('高价值客户'[累计金额分]),100)",money),
                  ("累计订单","SUM('高价值客户'[购买次数])","#,0"),
                  ("距末单天数","MAX('高价值客户'[间隔天数])","#,0")]
    vip = model_table(db,VIP,"""SELECT CAST(customer_id AS TEXT),segment,recency_days,frequency,monetary_cents
         FROM customer_rfm WHERE segment IN ('活跃高价值','待唤回高价值') ORDER BY customer_id""",
         [("客户编号","string"),("运营组","string"),("间隔天数","int64"),("购买次数","int64"),
          ("累计金额分","int64")],vip_measures)
    save(semantic/"model.bim",{"name":"Retail","compatibilityLevel":1567,
        "model":{"culture":"en-US","defaultPowerBIDataSourceVersion":"powerBI_V3",
                 "sourceQueryCulture":"en-US","tables":[fact,vip]}})
    save(definition/"version.json",{"$schema":REPORT_SCHEMA+"versionMetadata/1.0.0/schema.json","version":"2.0.0"})
    save(definition/"report.json",{"$schema":REPORT_SCHEMA+"report/2.1.0/schema.json","themeCollection":{}})
    pages=[]
    def page(title):
        name=key(title)
        pages.append(name)
        folder=definition/"pages"/name
        save(folder/"page.json",{"$schema":REPORT_SCHEMA+"page/2.0.0/schema.json","name":name,
             "displayName":title,"displayOption":"FitToPage","height":720,"width":1280})
        return folder

    measure_names={FACT:{v[0] for v in fact_measures},VIP:{v[0] for v in vip_measures}}
    def visual(folder,title,kind,rect,roles,entity=FACT,sort=None):
        def projection(field):
            expr = "Measure" if field in measure_names[entity] else "Column"
            return {expr:{"Expression":{"SourceRef":{"Entity":entity}},"Property":field}}
        def literal(value):
            return {"expr":{"Literal":{"Value":value}}}
        state={role:{"projections":[{"field":projection(field),"queryRef":entity+"."+field}
                                   for field in fields]} for role,fields in roles.items()}
        query={"queryState":state}
        if sort:
            query["sortDefinition"]={"sort":[{"field":projection(sort[0]),"direction":sort[1]}]}
        name=key(folder.name+title)
        x,y,w,h=rect
        save(folder/"visuals"/name/"visual.json",{"$schema":REPORT_SCHEMA+"visualContainer/2.1.0/schema.json",
            "name":name,"position":{"x":x,"y":y,"z":y+x,"width":w,"height":h},
            "visual":{"visualType":kind,"query":query,
                "visualContainerObjects":{"title":[{"properties":{"show":literal("true"),
                    "text":literal("'"+title+"'"),"fontSize":literal("13D")}}]}}})

    p=page("销售趋势")
    for i,field in enumerate(["GMV","订单数","客单价","复购率"]):
        visual(p,field,"card",(16+i*314,12,300,115),{"Values":[field]})
    visual(p,"月份 · 标价 GMV（美元）","lineChart",(16,142,960,550),
           {"Category":["月份"],"Y":["GMV"]},sort=("月份","Ascending"))
    visual(p,"年份","slicer",(990,142,270,325),{"Values":["年份"]})
    visual(p,"渠道","slicer",(990,485,270,207),{"Values":["渠道"]})
    p=page("品类贡献")
    visual(p,"各品类 GMV（美元）","barChart",(16,12,760,680),{"Category":["品类"],"Y":["GMV"]},sort=("GMV","Descending"))
    visual(p,"销售结构与估算毛利","tableEx",(788,12,470,402),{"Values":["品类","品类贡献率","估算毛利"]},sort=("品类贡献率","Descending"))
    visual(p,"渠道","slicer",(788,425,470,267),{"Values":["渠道"]})
    p=page("客户分层")
    visual(p,"各客群人数","barChart",(16,12,620,350),{"Category":["全期客群"],"Y":["客户数"]},sort=("客户数","Descending"))
    visual(p,"各客群标价 GMV","barChart",(650,12,610,350),{"Category":["全期客群"],"Y":["GMV"]},sort=("GMV","Descending"))
    visual(p,"全期 RFM 客群 · 截至末单次日","tableEx",(16,383,1244,309),
           {"Values":["全期客群","客户数","订单数","GMV","客单价","复购率"]},sort=("GMV","Descending"))
    p=page("高价值客户")
    visual(p,"高价值客户数","card",(16,12,315,115),{"Values":["名单人数"]},VIP)
    visual(p,"累计标价 GMV","card",(350,12,420,115),{"Values":["累计购买额"]},VIP)
    visual(p,"运营组","slicer",(815,12,445,175),{"Values":["运营组"]},VIP)
    visual(p,"高价值客户清单 · 按累计购买额排序","tableEx",(16,203,1244,489),
           {"Values":["客户编号","运营组","累计购买额","累计订单","距末单天数"]},VIP,("累计购买额","Descending"))
    save(definition/"pages/pages.json",{"$schema":REPORT_SCHEMA+"pagesMetadata/1.0.0/schema.json",
         "pageOrder":pages,"activePageName":pages[0]})
