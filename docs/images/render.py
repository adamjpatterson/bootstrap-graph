"""Render fixed-layout SVG documentation diagrams with the Python standard library.

Run: python docs/images/render.py
Explicit coordinates keep feedback arrows from reordering nodes across renderers.
"""
from pathlib import Path
import xml.etree.ElementTree as ET

NS = 'http://www.w3.org/2000/svg'
ET.register_namespace('', NS)
OUT = Path(__file__).resolve().parent
INK = '#475569'
BLUE = '#2563a6'


def element(parent, name, **attributes):
    return ET.SubElement(parent, f'{{{NS}}}{name}', {k.replace('_', '-'): str(v) for k, v in attributes.items()})


def canvas(width, height, title, description, background=True):
    svg = ET.Element(f'{{{NS}}}svg', {'viewBox': f'0 0 {width} {height}',
        'width': str(width), 'height': str(height), 'role': 'img', 'aria-labelledby': 'title description'})
    element(svg, 'title', id='title').text = title
    element(svg, 'desc', id='description').text = description
    if background:
        element(svg, 'rect', width=width, height=height, fill='#ffffff', rx=8)
    defs = element(svg, 'defs')
    for name, color in [('arrow', INK), ('restart', BLUE)]:
        marker = element(defs, 'marker', id=name, viewBox='0 0 10 10', refX=9, refY=5,
                         markerWidth=10, markerHeight=10, markerUnits='userSpaceOnUse', orient='auto')
        element(marker, 'path', d='M 0 0 L 10 5 L 0 10 z', fill=color)
    return svg


def text(svg, x, y, lines, size=20, color='#152536', background=None):
    if isinstance(lines, str):
        lines = [lines]
    if background:
        width = max(map(len, lines))*size*0.6+16
        height = len(lines)*size*1.24+8
        element(svg, 'rect', x=x-width/2, y=y-height/2, width=width, height=height, fill=background)
    node = element(svg, 'text', x=x, y=y, fill=color, font_family='Arial, Helvetica, sans-serif',
                   font_size=size, text_anchor='middle', dominant_baseline='middle')
    first = y - (len(lines)-1)*size*0.62
    for index, line in enumerate(lines):
        element(node, 'tspan', x=x, y=first+index*size*1.24).text = line


def node(svg, x, y, width, height, label):
    element(svg, 'rect', x=x, y=y, width=width, height=height, rx=6,
            fill='#edf5ff', stroke='#32658a', stroke_width=2)
    text(svg, x+width/2, y+height/2, label, size=22)


def arrow(svg, points, dashed=False):
    attributes = dict(points=' '.join(f'{x},{y}' for x, y in points), fill='none',
                      stroke=BLUE if dashed else INK, stroke_width=2,
                      stroke_linejoin='round', stroke_linecap='round',
                      marker_end='url(#restart)' if dashed else 'url(#arrow)')
    if dashed:
        attributes['stroke_dasharray'] = '7 6'
    element(svg, 'polyline', **attributes)


def frame(svg, bounds):
    """Add a padded outer frame inside the SVG so every renderer sees it."""
    x, y, width, height = bounds
    padding = 20
    x, y = x-padding, y-padding
    width, height = width+2*padding, height+2*padding
    svg.set('viewBox', f'{x} {y} {width} {height}')
    # Preserve proportions and use an even height for half-size README previews.
    svg.set('height', str(2*round(float(svg.get('width'))*height/width/2)))
    background = element(svg, 'rect', x=x, y=y, width=width, height=height, fill='#ffffff')
    svg.remove(background)
    svg.insert(2, background)
    border = element(svg, 'rect', x=x+2, y=y+2, width=width-4, height=height-4,
                     rx=12, fill='none', stroke='#cbd5e1', stroke_width=2)
    svg.remove(border)
    svg.insert(3, border)


def save(svg, name):
    name = f"{Path(name).stem}-{svg.get('width')}x{svg.get('height')}.svg"
    ET.indent(svg, space='  ')
    ET.ElementTree(svg).write(OUT/name, encoding='utf-8', xml_declaration=True)


def process_workflow():
    svg = canvas(760, 900, 'Initial editable process',
        'Bootstrap instructions direct the model to Orient. Act leads to Review; Review can act again, preserve, or finish. '
        'Preserve can return to Orient or Act, or finish. Explicit consolidation starts a fresh Host cycle.')
    element(svg, 'rect', x=12, y=12, width=736, height=876, rx=12,
            fill='none', stroke='#cbd5e1', stroke_width=2)
    element(svg, 'rect', x=45, y=160, width=630, height=685, rx=10,
            fill='#f8fafc', stroke='#cbd5e1', stroke_width=2)
    # Draw the heading after edges so the entry arrow does not cross its text.
    arrow(svg, [(300,104),(300,200)])
    arrow(svg, [(300,264),(300,320)])
    arrow(svg, [(300,384),(300,440)])
    arrow(svg, [(300,504),(300,560)])
    arrow(svg, [(300,624),(300,760)])
    arrow(svg, [(190,472),(145,472),(145,352),(190,352)])
    arrow(svg, [(410,592),(480,592),(480,352),(410,352)])
    arrow(svg, [(190,592),(95,592),(95,232),(190,232)])
    arrow(svg, [(410,232),(640,232),(640,792),(410,792)])
    arrow(svg, [(410,472),(590,472),(590,792),(410,792)])
    arrow(svg, [(410,592),(710,592),(710,72),(410,72)], dashed=True)
    for label, y in [('Bootstrap',40),('q:Orient',200),('q:Act',320),
                     ('q:Review',440),('q:Preserve',560),('q:Finish',760)]:
        node(svg,190,y,220,64,label)
    text(svg,300,177,'Initial editable process',size=20,background='#f8fafc')
    text(svg,300,145,'Process entry',size=17,background='#ffffff')
    element(svg,'rect',x=234,y=398,width=132,height=28,rx=5,
            fill='#ffffff',stroke='#cbd5e1',stroke_width=1)
    text(svg,300,412,'Assess result',size=17)
    element(svg,'rect',x=184,y=658,width=232,height=58,rx=5,
            fill='#ffffff',stroke='#cbd5e1',stroke_width=1)
    text(svg,300,687,['Organize retained work', 'or finish'],size=18)
    text(svg,585,115,['Consolidate', 'Fresh cycle'],size=20,color=BLUE)
    element(svg,'rect',x=533,y=681,width=114,height=58,rx=5,
            fill='#ffffff',stroke='#cbd5e1',stroke_width=1)
    text(svg,590,710,['Finish when', 'ready'],size=17)
    text(svg,380,867,'Procedures and relationships remain model-editable',size=19)
    save(svg, 'workflow-entry.svg')


if __name__ == '__main__':
    process_workflow()
