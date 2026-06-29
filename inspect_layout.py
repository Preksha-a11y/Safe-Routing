from pptx import Presentation
prs = Presentation('research/presentation.pptx')

layout = prs.slides[2].slide_layout
print('TITLE layout shapes:')
for sh in layout.shapes:
    if sh.has_text_frame:
        idx = sh.placeholder_format.idx if sh.is_placeholder else 'N/A'
        left = int(sh.left/914400*2.54)
        top  = int(sh.top/914400*2.54)
        w    = int(sh.width/914400*2.54)
        h    = int(sh.height/914400*2.54)
        print(f'  {sh.name} | idx={idx} | pos: {left}cm,{top}cm  {w}x{h}cm | text={repr(sh.text_frame.text[:60])}')

print()
print('Slide 3 placeholders:')
for ph in prs.slides[2].placeholders:
    print(f'  idx={ph.placeholder_format.idx} name={ph.name} text={repr(ph.text_frame.text[:60])}')

print()
print('Slide 4 placeholders:')
for ph in prs.slides[3].placeholders:
    print(f'  idx={ph.placeholder_format.idx} name={ph.name} text={repr(ph.text_frame.text[:60])}')
