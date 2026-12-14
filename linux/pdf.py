#!/usr/bin/python3 -I
"""Print-ready A4 reports via the system's Qt 5 PDF paint engine."""
import json, sys, collections, re
from PyQt5.QtCore import QBuffer,QPointF,QIODevice,QRectF,QMarginsF,Qt,QByteArray
from PyQt5.QtGui import (QGuiApplication,QFont,QFontMetricsF,QPdfWriter,QPageSize,
    QPageLayout,QPainter,QColor,QPen,QFontDatabase)
app=QGuiApplication(['attendance-pdf'])
from functools import lru_cache
stream=sys.stdin.buffer
fontdb=QFontDatabase()
installed={family.lower():family for family in fontdb.families()}
cjk=fontdb.families(QFontDatabase.SimplifiedChinese)
preferences={
    'title':['FZXiaoBiaoSong-B05S','方正小标宋简体','Source Han Serif SC','Noto Serif CJK SC','SimSun'],
    'head':['SimHei','黑体','Source Han Sans SC','Noto Sans CJK SC','WenQuanYi Micro Hei'],
    'body':['FangSong','仿宋','FangSong_GB2312','STFangsong','Source Han Serif SC','Noto Serif CJK SC','SimSun','Noto Sans CJK SC'],
    'num':['Times New Roman','Liberation Serif','Nimbus Roman','DejaVu Serif'],
}
faces={}
for role in ('title','head','body','num'):
    size=int(stream.readline())
    if size:
        handle=QFontDatabase.addApplicationFontFromData(QByteArray(stream.read(size)))
        families=QFontDatabase.applicationFontFamilies(handle) if handle>=0 else []
        if not families:raise RuntimeError('无法载入内置字体 '+preferences[role][0])
        faces[role]=families[0]
    else:
        fallback='Serif' if role=='num' else (cjk[0] if cjk else '')
        faces[role]=next((installed[f.lower()] for f in preferences[role] if f.lower() in installed),fallback)
        if not faces[role]:raise RuntimeError('请安装中文字体，如 fonts-noto-cjk')
payload=json.loads(stream.read().decode('utf-8'))
data=payload['Data']
people=data.get('People') or []
lines=data.get('Lines') or []
raw=payload['Raw']
tot=data['Total']
kind=payload['Kind']
period=payload['Start'].replace('-','.')+'-'+payload['End'].replace('-','.')
title=(payload['Unit'].strip()+payload['Title'].strip()+ (kind if kind in ('统计','明细') else '')+'（'+period+'）')
buf=QByteArray();device=QBuffer(buf);device.open(QIODevice.WriteOnly)
pdf=QPdfWriter(device);pdf.setResolution(216);pdf.setTitle(title);pdf.setCreator('考勤报表')
pdf.setPageLayout(QPageLayout(QPageSize(QPageSize.A4),QPageLayout.Landscape,QMarginsF(0,0,0,0),QPageLayout.Point))
p=QPainter(pdf)
if not p.isActive():raise RuntimeError('无法创建 PDF')
p.scale(3,3)
ink='#111111';border='#444444'
left=27;right=815;W=right-left;page=0
@lru_cache(maxsize=32)
def font(size,role):
    f=QFont(faces[role]);f.setPixelSize(round(size*4));f.setHintingPreference(QFont.PreferNoHinting)
    return f
@lru_cache(maxsize=32)
def metrics(size,role):
    return QFontMetricsF(font(size,role))
# Numeric dates, times, counts and durations use the Western typeface, including separators.
runs=re.compile(r'[0-9]+(?:[.:/-][0-9]+)*|[^0-9]+')
def fill(x,y,w,h,c):p.fillRect(QRectF(x,y,w,h),QColor(c))
def line(a,b,c,d,color=border,width=.45):
    pen=QPen(QColor(color));pen.setWidthF(width);p.setPen(pen);p.drawLine(QRectF(a,b,c-a,d-b).topLeft(),QRectF(a,b,c-a,d-b).bottomRight())
def text(x,y,w,h,s,size=9,color=ink,bold=False,align='center'):
    s=str(s)
    if not s:return
    role='title' if size==22 else ('head' if bold else 'body')
    parts=[]
    for chunk in runs.findall(s):
        k='num' if chunk[0] in '0123456789' else role
        m=metrics(size,k)
        advance=m.horizontalAdvance(chunk) if hasattr(m,'horizontalAdvance') else m.width(chunk)
        parts.append((chunk,k,advance))
    width=sum(part[2] for part in parts)
    scale=min(1,(w-4)*4/max(width,1))
    p.save();p.setPen(QColor(color));p.translate(x+w/2,y+h/2);p.scale(scale/4,.25)
    pos=-width/2
    for chunk,k,advance in parts:
        m=metrics(size,k)
        p.setFont(font(size,k))
        p.drawText(QPointF(pos,(m.ascent()-m.descent())/2),chunk)
        pos+=advance
    p.restore()
def start():
    global page
    if page and not pdf.newPage():raise RuntimeError('分页失败')
    page+=1
    text(left,12,W,40,title,22,ink,True)

def grid(x,y,w,h,value,bold=False,size=9,thick=False):
    fill(x,y,w,h,'#ffffff')
    v=str(value).split('\n')
    each=min(13,h/len(v))
    offset=(h-each*len(v))/2
    for j,s in enumerate(v):
        text(x+1,y+offset+j*each,w-2,each,s,size,ink,bold)
    line(x,y,x+w,y);line(x,y+h,x+w,y+h)
    line(x,y,x,y+h);line(x+w,y,x+w,y+h)

def row(y,h,widths,values,bold=False):
    x=left
    for w,v in zip(widths,values):
        grid(x,y,w,h,v,bold,9 if bold else 8.75);x+=w
def chunks(seq,n):
    for i in range(0,len(seq),n):yield seq[i:i+n]
def wrap(v,n):
    v=str(v).replace('\n',' ').strip()
    return '\n'.join(chunks(v,n))
def simple(headers,widths,rows,capacity):
    if not rows:rows=[['无记录']+['']*(len(widths)-1)]
    if len(rows)>capacity and len(rows)%capacity==1:
        capacity-=1
    for segment in chunks(rows,capacity):
        start();row(58,24,widths,headers,True)
        h=min(25,478/capacity)
        for i,v in enumerate(segment):row(82+h*i,h,widths,v,False)
        line(left,58,right,58,ink,.95);line(left,82+h*len(segment),right,82+h*len(segment),ink,.95)

if kind=='统计':
    values=[]
    for d in people+[dict(tot,Name='合计')]:
        values.append([d['Name'],d['Days'],d['Full'],d['Absent'],d['Days']*4]+[d[k] for k in ('Filled','Missing','Late','LateMin','Early','EarlyMin','Unused','Count')])
    simple(['姓名','应勤天数','四卡齐全','全天无卡','应打卡','已打卡','缺卡','迟到次数','迟到分钟','早退次数','早退分钟','额外打卡','原始卡数'],[114,60,62,61,54,54,48,54,57,54,57,57,56],values,26)
elif kind=='明细':
    rec=collections.defaultdict(list)
    for name,uid,stamp,at in raw:rec[(stamp,name,uid)].append(at)
    values=[]
    for k in sorted(rec):
        for sub in chunks(rec[k],8):values.append([k[0],k[1],k[2],'    '.join(sub)])
    simple(['日期','姓名','设备编号','打卡时间'],[84,126,65,513],values,25)
else:
    widths=[54,67,50,50,50,50,79,116,207,65]
    headers=['日期','姓名','上班','下班','上班','下班','打卡情况','额外打卡','备注','本人签字']
    def header():
        start();x=left
        for i,w in enumerate(widths):
            if 2<=i<=5:
                if i%2==0:grid(x,56,w*2,16,'上午' if i==2 else '下午',True)
                grid(x,72,w,16,headers[i],True)
            else:grid(x,56,w,32,headers[i],True)
            x+=w
        line(left,56,right,56,ink,1)
    grouped=collections.OrderedDict()
    for d in sorted(lines,key=lambda a:a['Date']):
        if d['BlankRest'] and not d['Edit']['Reason'].strip():continue
        slots=[(t[:8] if t else '缺卡') if d['Work'] else '—' for t in d['Slots']]
        status=d['Status'].replace(' · ','、')
        if len(status)>9:status=status.replace('、','\n')
        extras=['  '.join(pair) for pair in chunks([t[:8] for t in (d['Other'] or [])],2)]
        notes=wrap(d['Edit']['Reason'],22).split('\n')
        count=max(len(notes),len(extras),1)
        for offset in range(0,count,18):
            show=lambda v:'\n'.join(v[offset:offset+18])
            values=[d['Name']]+(slots+[status] if offset==0 else ['']*4+['续'])+[show(extras),show(notes),'']
            height=max(19,11*max(len(v.split('\n')) for v in values)+3)
            grouped.setdefault((d['Date'],d['Week']),[]).append((height,values))
    if not grouped:
        header()
        grid(left,88,right-left,30,'所选日期无应勤人员、打卡或备注')
    y=999
    for (iso,week),entries in grouped.items():
        label=iso if payload['Start'][:4]!=payload['End'][:4] else iso[5:].replace('-','月')+'日'
        date=label+'\n'+week
        # Keep standard 25-person sections together when a few rows need two lines.
        # Use the spare height in single-line rows before adding another page.
        for k in range(0,len(entries),25):
            block=entries[k:k+25]
            excess=sum(h for h,_ in block)-475
            plain=sum(h==19 for h,_ in block)
            if 0<excess<=2*plain:
                entries[k:k+25]=[(19-excess/plain if h==19 else h,v) for h,v in block]
        height=sum(h for h,_ in entries)
        if (height<=476 and y+height>564) or (height>476 and y>88 and y+entries[0][0]+entries[1][0]>564):
            y=999
        i=0
        while i<len(entries):
            if y+entries[i][0]>564:
                header();y=88
            top=y;first=i
            while i<len(entries) and y+entries[i][0]<=564:
                h,values=entries[i]
                # Move a pair to the continuation page instead of leaving just one row.
                if i-first>=2 and i+2==len(entries) and y+h+entries[i+1][0]>564:break
                if i==first and h<25 and (i+1==len(entries) or y+h+entries[i+1][0]>564):
                    if y+26>564:break
                    h=26
                x=left+widths[0]
                for col,(w,v) in enumerate(zip(widths[1:],values)):
                    grid(x,y,w,h,v,False,8.5 if col>=5 else 9)
                    x+=w
                y+=h;i+=1
            if i==first:y=999;continue
            grid(left,top,widths[0],y-top,date,False,9)
            line(left,y,right,y,ink,.85)
            if i<len(entries):y=999

if not p.end():raise RuntimeError('PDF 写入失败')
del pdf
device.close()
if not bytes(buf).rstrip().endswith(b'%%EOF'):raise RuntimeError('PDF 文件不完整')
# Qt 5 can map a shared glyph to a Unicode radical instead of the original
# Chinese character. Correct only the text extraction map, preserving all offsets.
import re,unicodedata
from PyQt5.QtGui import QRawFont
chars=set(chr(i) for i in range(0x2e80,0x2fe0))
original=set(ch for ch in json.dumps(payload,ensure_ascii=False) if 0x3400<=ord(ch)<=0x9fff)
original.update('日期姓名本人签字所选日期无应勤人员打卡或备注')
mapping={}
for role in faces:
    native=QRawFont.fromFont(font(9,role))
    if not native.isValid():continue
    byGlyph={}
    for ch in original:
        idx=native.glyphIndexesForString(ch)
        if idx and idx[0]:byGlyph[idx[0]]=ch
    for ch in chars:
        idx=native.glyphIndexesForString(ch)
        if idx and idx[0] in byGlyph:
            mapping[('<%04X>'%ord(ch)).encode()]=('<%04X>'%ord(byGlyph[idx[0]])).encode()
mapping[b'<0009>']=b'<0020>'
def correct(m):
    return re.sub(rb'<[0-9A-F]{4}>',lambda v:mapping.get(v[0],v[0]),m[0])
def cmap(m):
    return re.sub(rb'\[[^\]]+\]',correct,m[0])
contents=re.sub(rb'begincmap.*?endcmap',cmap,bytes(buf),flags=re.S)
sys.stdout.buffer.write(contents)
