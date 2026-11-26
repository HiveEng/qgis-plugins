"""Fake StatCan responses shaped like the real services, for tests."""
SERVICE_INFO = {"layers": [{"id": 10, "name": "ADA - lada000b21a_e"}, {"id": 12, "name": "DA - lda_000b21s_e"},
                           {"id": 13, "name": "DB - ldb_000b21s_e"}, {"id": 7, "name": "CSD - lcsd000b21a_e"}]}


def da(uid, x0, y0, with_dguid=True):
    ring = [[x0, y0], [x0, y0 + 0.01], [x0 + 0.01, y0 + 0.01], [x0 + 0.01, y0], [x0, y0]]  # clockwise
    a = {"DAUID": uid, "PRUID": "12", "LANDAREA": 0.8}
    if with_dguid:
        a["DGUID"] = "2021S0512" + uid
    return {"attributes": a, "geometry": {"rings": [ring]}}


STRUCTURE = """<?xml version="1.0" encoding="UTF-8"?>
<mes:Structure xmlns:mes="http://www.sdmx.org/resources/sdmxml/schemas/v2_1/message"
  xmlns:str="http://www.sdmx.org/resources/sdmxml/schemas/v2_1/structure"
  xmlns:com="http://www.sdmx.org/resources/sdmxml/schemas/v2_1/common">
 <mes:Structures><str:Codelists>
  <str:Codelist id="CL_GENDER"><com:Name xml:lang="en">Gender</com:Name>
   <str:Code id="1"><com:Name xml:lang="en">Total - Gender</com:Name></str:Code></str:Codelist>
  <str:Codelist id="CL_CHARACTERISTIC"><com:Name xml:lang="en">Characteristic</com:Name>
   <str:Code id="1"><com:Name xml:lang="fr">Population, 2021</com:Name><com:Name xml:lang="en">Population, 2021</com:Name></str:Code>
   <str:Code id="2"><com:Name xml:lang="en">Population, 2016</com:Name></str:Code>
   <str:Code id="3"><com:Name xml:lang="en">Population percentage change, 2016 to 2021</com:Name></str:Code>
   <str:Code id="4"><com:Name xml:lang="en">Total private dwellings</com:Name></str:Code>
   <str:Code id="6"><com:Name xml:lang="en">Population density per square kilometre</com:Name></str:Code>
   <str:Code id="7"><com:Name xml:lang="en">Land area in square kilometres</com:Name></str:Code>
   <str:Code id="2611"><com:Name xml:lang="en">Car, truck or van</com:Name></str:Code>
  </str:Codelist></str:Codelists></mes:Structures></mes:Structure>"""

VALUES = {"1": 512.0, "4": 230.0, "6": 640.0, "7": 0.8, "3": 2.5, "2611": 300.0}


def csv_for(url):
    import re
    import urllib.parse
    key = urllib.parse.unquote(url.split("/data/")[1].split("?")[0].split("/", 1)[1])
    _f, geos, _g, chars, _s = key.split(".")
    lines = ["DATAFLOW,FREQ,REF_AREA,GENDER,CHARACTERISTIC,STATISTIC,TIME_PERIOD,OBS_VALUE"]
    for g in geos.split("+"):
        for c in chars.split("+"):
            v = "x" if g.endswith("99") else VALUES.get(c, "")
            lines.append(f"STC_CP:DF_DA(1.0),A5,{g},1,{c},1,2021,{v}")
    return "\n".join(lines)


class CensusHttp:
    def __init__(self, n=3, strict=False):
        self.n, self.calls, self.strict = n, [], strict

    def get_json(self, url):
        self.calls.append(url)
        if url.endswith("MapServer?f=json"):
            return SERVICE_INFO
        if "/7/query?" in url:  # CSD layer, for the CHSP join
            ring = [[-63.7, 44.5], [-63.7, 44.8], [-63.4, 44.8], [-63.4, 44.5], [-63.7, 44.5]]
            feats = [{"attributes": {"CSDUID": uid, "CSDNAME": name, "DGUID": "2021A0005" + uid},
                      "geometry": {"rings": [ring]}} for uid, name in (("1209034", "Halifax"), ("1209999", "Nowhere"))]
            return {"features": feats, "exceededTransferLimit": False}
        if "getFullTableDownloadCSV" in url:
            return {"status": "SUCCESS", "object": "https://www150.statcan.gc.ca/n1/tbl/csv/46100089-eng.zip"}
        if "/12/query?" in url:
            import urllib.parse
            q = dict(urllib.parse.parse_qsl(url.split("?", 1)[1]))
            off, page = int(q["resultOffset"]), int(q["resultRecordCount"])
            allf = [da(f"1209{i:04d}", -63.6 + i * 0.01, 44.6, with_dguid=(i % 2 == 0)) for i in range(self.n)]
            chunk = allf[off:off + page]
            return {"features": chunk, "exceededTransferLimit": off + page < len(allf)}
        raise RuntimeError("unexpected " + url)

    def get_text(self, url, accept=None):
        self.calls.append(url)
        if "/dataflow/" in url:
            return STRUCTURE
        if "/data/" in url:
            key = url.split("/data/")[1].split("?")[0].split("/", 1)[1]
            _f, geos, _g, chars, _s = key.split(".")
            if self.strict and "+" in geos and "+" in chars:
                raise RuntimeError("server replied: Internal Server Error")   # what the live API did
            if self.strict and any(g.endswith("0005") for g in geos.split("+")) and chars:
                raise RuntimeError("server replied: Internal Server Error")   # only the wildcard works here
            if self.strict and any(g.endswith("0007") for g in geos.split("+")):
                raise RuntimeError("server replied: Internal Server Error")   # nothing works
            if chars == "":  # wildcard: every characteristic
                url = url.replace(f".{geos}.1..1", f".{geos}.1.{'+'.join(VALUES)}.1")
            return csv_for(url)
        raise RuntimeError("unexpected " + url)


CHSP_CSV = """REF_DATE,GEO,DGUID,Property type,Estimates,UOM,UOM_ID,SCALAR_FACTOR,SCALAR_ID,VECTOR,COORDINATE,VALUE,STATUS,SYMBOL,TERMINATED,DECIMALS
2019,"Halifax, Nova Scotia",2016A00051209034,"Total, all property types",Number of residential properties,Number,223,units,0,v1,1.1.1,120000,,,,0
2019,"Halifax, Nova Scotia",2016A00051209034,"Total, all property types",Median assessment value,Dollars,81,units,0,v2,1.1.2,250000,,,,0
2022,"Halifax, Nova Scotia",2016A00051209034,"Total, all property types",Median assessment value,Dollars,81,units,0,v2,1.1.2,300000,,,,0
2022,"Halifax, Nova Scotia",2016A00051209034,Single-detached house,Median assessment value,Dollars,81,units,0,v3,1.2.2,350000,,,,0
2022,Nova Scotia,2016A000212,"Total, all property types",Median assessment value,Dollars,81,units,0,v4,2.1.2,210000,,,,0
"""


def chsp_zip():
    import io
    import zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("46100089.csv", CHSP_CSV)
        z.writestr("46100089_MetaData.csv", "metadata")
    return buf.getvalue()
