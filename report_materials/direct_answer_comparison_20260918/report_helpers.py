def q(tag):
    (prefix, name) = tag.split(':')
    return '{' + NS[prefix] + '}' + name

def sub(parent, tag, **attrs):
    return E.SubElement(parent, q(tag), {k: str(v) for (k, v) in attrs.items()})

def read(name):
    return E.fromstring(files[name])

def save(name, root):
    files[name] = E.tostring(root, encoding='UTF-8', xml_declaration=True, standalone=True)

def slide(i):
    return read(f'ppt/slides/slide{i}.xml')

def write_slide(i, root):
    save(f'ppt/slides/slide{i}.xml', root)

def text(node):
    return ''.join(node.xpath('.//a:t/text()', namespaces=NS))

def replace(root, old, new):
    found = root.xpath('.//a:t[text()=$v]', namespaces=NS, v=old)
    assert len(found) == 1, (old, len(found))
    found[0].text = new

def replace_paragraphs(root, shape_id, lines, size=2300):
    body = root.xpath('.//p:sp[p:nvSpPr/p:cNvPr/@id=$v]/p:txBody', namespaces=NS, v=str(shape_id))[0]
    ps = body.findall('a:p', NS)
    assert len(ps) == len(lines), (len(ps), len(lines))
    for (p, line) in zip(ps, lines):
        ts = p.findall('.//a:t', NS)
        ts[0].text = line
        for t in ts[1:]:
            t.text = ''
        for rp in p.findall('.//a:rPr', NS):
            rp.set('sz', str(size))

def blank(title):
    r = deepcopy(slide(8))
    tree = r.find('p:cSld/p:spTree', NS)
    for node in list(tree):
        if node.tag in [q('p:nvGrpSpPr'), q('p:grpSpPr')]:
            continue
        ph = node.find('.//p:ph', NS)
        if ph is not None and ph.get('type') in ['title', 'sldNum']:
            if ph.get('type') == 'title':
                ts = node.findall('.//a:t', NS)
                ts[0].text = title
                for t in ts[1:]:
                    t.text = ''
        else:
            tree.remove(node)
    return r

def box(root, x, y, w, h, lines, size=20, color='202B33', fill=None, bold=False):
    tree = root.find('p:cSld/p:spTree', NS)
    sp = sub(tree, 'p:sp')
    nv = sub(sp, 'p:nvSpPr')
    sid = 200 + len(tree)
    sub(nv, 'p:cNvPr', id=sid, name=f'Report text {sid}')
    sub(nv, 'p:cNvSpPr', txBox=1)
    sub(nv, 'p:nvPr')
    pr = sub(sp, 'p:spPr')
    xf = sub(pr, 'a:xfrm')
    sub(xf, 'a:off', x=round(x * 914400), y=round(y * 914400))
    sub(xf, 'a:ext', cx=round(w * 914400), cy=round(h * 914400))
    sub(sub(pr, 'a:prstGeom', prst='rect'), 'a:avLst')
    if fill:
        sub(sub(pr, 'a:solidFill'), 'a:srgbClr', val=fill)
    else:
        sub(pr, 'a:noFill')
    sub(sub(pr, 'a:ln'), 'a:noFill')
    body = sub(sp, 'p:txBody')
    sub(sub(body, 'a:bodyPr', wrap='square', lIns=100000, rIns=100000, tIns=60000, bIns=30000, anchor='t'), 'a:noAutofit')
    sub(body, 'a:lstStyle')
    for line in lines:
        p = sub(body, 'a:p')
        pp = sub(p, 'a:pPr', marL=0, indent=0)
        sub(sub(pp, 'a:lnSpc'), 'a:spcPct', val=112000)
        sub(sub(pp, 'a:spcAft'), 'a:spcPts', val=400)
        sub(pp, 'a:buNone')
        run = sub(p, 'a:r')
        rp = sub(run, 'a:rPr', lang='zh-TW', sz=round(size * 100), b=int(bold))
        sub(sub(rp, 'a:solidFill'), 'a:srgbClr', val=color)
        sub(rp, 'a:latin', typeface='Noto Sans CJK TC')
        sub(rp, 'a:ea', typeface='Noto Sans CJK TC')
        sub(run, 'a:t').text = line
