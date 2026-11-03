import html
import json
from pathlib import Path

ROOT = Path(__file__).parent
data = json.loads((ROOT / 'candidate.json').read_text(encoding='utf-8'))
W, H = 1530, 1510
BW = 360
X = {0: 65, 1: 585, 2: 1105}
Y = {0: 95, 1: 455, 2: 840, 3: 1210}
boxes = {}
for item in data['types']:
    h = 66 + 24 * len(item.get('attributes', [])) + (16 if item.get('methods') else 0) + 24 * len(item.get('methods', []))
    boxes[item['id']] = (X[item['col']], Y[item['row']], BW, h)

parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{W}" height="{H}" viewBox="0 0 {W} {H}">',
 '<defs><marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse"><path d="M 0 0 L 10 5 L 0 10 z" fill="#52616c"/></marker><marker id="diamond" viewBox="0 0 16 12" refX="1" refY="6" markerWidth="16" markerHeight="12" orient="auto"><path d="M 1 6 L 8 1 L 15 6 L 8 11 Z" fill="#52616c"/></marker></defs>',
 '<rect width="100%" height="100%" fill="#fff"/>',
 '<text x="65" y="42" font-family="Arial,sans-serif" font-size="27" font-weight="700" fill="#183347">TESTCASE GENERATOR — CLASS DIAGRAM</text>',
 '<text x="65" y="68" font-family="Arial,sans-serif" font-size="15" fill="#52616c">UML / Visual Paradigm style · mô hình khái niệm từ hệ thống dữ liệu và luồng sinh testcase</text>']

def port(key, side):
    x, y, w, h = boxes[key]
    return {'L': (x, y+h/2), 'R': (x+w, y+h/2), 'T': (x+w/2, y), 'B': (x+w/2, y+h)}[side]

edges = [
 # Multiplicity at an endpoint answers how many instances of that endpoint
 # one instance at the opposite endpoint can be linked to.
 ('problem','R','approach','L','sở hữu','composition','1','0..*'),
 ('approach','R','reference','L','cài đặt','association','1','0..1'),
 ('problem','B','test_model','T','xây mô hình','dependency',None,None),
 ('test_model','B','obligation','T','gồm','composition',None,None),
 ('generator','L','test_model','R','đọc ràng buộc','dependency',None,None),
 ('generator','B','proposal','T','sinh','dependency',None,None),
 ('certifier','L','generator','R','nhận đề xuất','dependency',None,None),
 ('certifier','T','reference','B','đối chiếu','association',None,None),
 ('certifier','B','case','T','chấp nhận','dependency',None,None),
 ('case','L','proposal','R','chứng nhận','dependency',None,None),
 ('suite','T','case','B','gồm','composition',None,None),
]
for a, sa, b, sb, label, kind, a_count, b_count in edges:
    x1,y1=port(a,sa); x2,y2=port(b,sb)
    dash=' stroke-dasharray="8 5"' if kind=='dependency' else ''
    end=' marker-end="url(#arrow)"' if kind=='dependency' else ''
    start=' marker-start="url(#diamond)"' if kind=='composition' else ''
    parts.append(f'<path d="M {x1:.1f} {y1:.1f} L {x2:.1f} {y2:.1f}" fill="none" stroke="#52616c" stroke-width="1.8"{dash}{start}{end}/>')
    mx,my=(x1+x2)/2,(y1+y2)/2
    if abs(x2-x1)>abs(y2-y1): my-=9
    else: mx+=10
    tw=max(56,len(label)*7.2)
    parts.append(f'<rect x="{mx-3:.1f}" y="{my-15:.1f}" width="{tw:.1f}" height="19" fill="white" opacity=".94"/>')
    parts.append(f'<text x="{mx:.1f}" y="{my:.1f}" font-family="Arial,sans-serif" font-size="13" fill="#344956">{html.escape(label)}</text>')
    for px,py,side,count in ((x1,y1,sa,a_count),(x2,y2,sb,b_count)):
        if not count: continue
        if side=='R': tx,ty=px+11,py+18
        elif side=='L': tx,ty=px-43,py+18
        elif side=='B': tx,ty=px+12,py+22
        else: tx,ty=px+12,py-10
        parts.append(f'<rect x="{tx-3:.1f}" y="{ty-14:.1f}" width="42" height="19" fill="white" opacity=".96"/>')
        parts.append(f'<text x="{tx:.1f}" y="{ty:.1f}" font-family="Arial,sans-serif" font-size="13" font-weight="700" fill="#253f4d">{count}</text>')

# Long domain association uses the clear gutter below the second row.
x1,y1=port('problem','L'); x2,y2=port('case','T')
parts.append(f'<path d="M {x1} {y1} H 28 V 800 H {x2} V {y2}" fill="none" stroke="#52616c" stroke-width="1.8"/>')
parts.append('<text x="40" y="791" font-family="Arial,sans-serif" font-size="13" fill="#344956">Problem có TestCase</text>')
parts.append(f'<text x="36" y="{y1+30:.1f}" font-family="Arial,sans-serif" font-size="13" font-weight="700" fill="#253f4d">1</text>')
parts.append(f'<text x="{x2+10:.1f}" y="{y2-10:.1f}" font-family="Arial,sans-serif" font-size="13" font-weight="700" fill="#253f4d">0..*</text>')

for item in data['types']:
    x,y,w,h=boxes[item['id']]
    attrs=item.get('attributes',[]); methods=item.get('methods',[])
    kind=item['kind']
    stereotype={'abstract':'«abstract»','record':'«record»','interface':'«interface»','enum':'«enumeration»'}.get(kind,'')
    parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="#81ccef" stroke="#3c5b6a" stroke-width="1.8"/>')
    if stereotype:
        parts.append(f'<text x="{x+w/2}" y="{y+18}" text-anchor="middle" font-family="Arial,sans-serif" font-size="12" fill="#223c4a">{stereotype}</text>')
    name_y=y+(39 if stereotype else 28)
    parts.append(f'<text x="{x+w/2}" y="{name_y}" text-anchor="middle" font-family="Arial,sans-serif" font-size="17" font-weight="700" fill="#082c40">{item["label"]}</text>')
    header=y+51
    parts.append(f'<path d="M {x} {header} H {x+w}" stroke="#3c5b6a" stroke-width="1.3"/>')
    ty=header+21
    for a in attrs:
        prefix='-' if a.get('visibility','private')=='private' else '+'
        parts.append(f'<text x="{x+12}" y="{ty}" font-family="Arial,sans-serif" font-size="14" fill="#143747">{html.escape(prefix+" "+a["name"]+": "+a.get("type",""))}</text>')
        ty+=24
    if methods:
        line=header+10+24*len(attrs)
        parts.append(f'<path d="M {x} {line} H {x+w}" stroke="#3c5b6a" stroke-width="1.3"/>')
        ty=line+23
        for m in methods:
            sig='+ '+m['name']+'('+m.get('parameters','')+'): '+m.get('returns','void')
            parts.append(f'<text x="{x+12}" y="{ty}" font-family="Arial,sans-serif" font-size="13" fill="#143747">{html.escape(sig)}</text>')
            ty+=24

parts += ['<text x="65" y="1470" font-family="Arial,sans-serif" font-size="13" fill="#52616c">Chú giải: ◆ composition · đường liền association · đường đứt và mũi tên dependency. Bội số ghi trên đường nối.</text>','</svg>']
(ROOT/'testcase-generator-v2.svg').write_text('\n'.join(parts),encoding='utf-8')
print(ROOT/'testcase-generator-v2.svg')
