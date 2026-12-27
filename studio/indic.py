"""Shape Devanagari clusters as whole words before applying any highlight."""
from functools import lru_cache
import os
from pathlib import Path
import re
import struct

from PIL import Image, ImageDraw, ImageFilter, ImageFont, features


DEVANAGARI = re.compile(r'[\u0900-\u097f]')
FONT_ERROR = 'Install Nirmala UI or Mangal for Hindi captions, or select Roman Hinglish.'


def _windows_mask(text, size):
    # Windows Pillow builds can lack FriBidi/RAQM. Uniscribe does reordering,
    # conjunct formation and font fallback using the system's Indic fonts.
    import ctypes as c
    from ctypes import wintypes
    gdi, usp = c.WinDLL('gdi32'), c.WinDLL('usp10')
    ptr, integer, byref = c.c_void_p, c.c_int, c.byref
    for func in (gdi.CreateCompatibleDC, gdi.CreateFontW, gdi.CreateDIBSection, gdi.SelectObject, gdi.GetStockObject):
        func.restype = ptr
    usp.ScriptString_pSize.restype = c.POINTER(wintypes.SIZE)
    dc = ptr(gdi.CreateCompatibleDC(None))
    font = bitmap = None
    analysis, pixels = ptr(), ptr()
    try:
        if not dc:
            raise ValueError(FONT_ERROR)
        for family in ('Nirmala UI','Mangal'):
            font = ptr(gdi.CreateFontW(-size,0,0,0,700,0,0,0,1,0,0,4,0,family))
            name = c.create_unicode_buffer(64)
            if font and gdi.SelectObject(dc,font) and gdi.GetTextFaceW(dc,64,name) and name.value==family:
                break
            if font:
                gdi.SelectObject(dc,ptr(gdi.GetStockObject(13)))
                gdi.DeleteObject(font)
                font = None
        else:
            raise ValueError(FONT_ERROR)
        count = len(text.encode('utf-16-le'))//2
        # SSA_GLYPHS | SSA_FALLBACK. Pass the UTF-16 code unit count.
        if usp.ScriptStringAnalyse(dc,text,count,count*2+16,-1,0x80|0x20,0,
                                   None,None,None,None,None,byref(analysis)) < 0:
            raise ValueError(FONT_ERROR)
        extent = usp.ScriptString_pSize(analysis)
        if not extent:
            raise ValueError(FONT_ERROR)
        w,h = extent.contents.cx+24, extent.contents.cy+24
        if not (24<w<=16384 and 24<h<1024):
            raise ValueError('Shorten the caption or split long words.')
        # A top-down 32-bit DIB avoids both bottom-up addressing and row padding.
        header = struct.pack('<IiiHH24x',40,w,-h,1,32)
        bitmap = ptr(gdi.CreateDIBSection(dc,header,0,byref(pixels),None,0))
        if not bitmap or not pixels or not gdi.SelectObject(dc,bitmap):
            raise ValueError(FONT_ERROR)
        c.memset(pixels,0,4*w*h)
        gdi.SetTextColor(dc,0xffffff)
        gdi.SetBkColor(dc,0)
        if usp.ScriptStringOut(analysis,12,12,0,None,0,0,False) < 0:
            raise ValueError(FONT_ERROR)
        gdi.GdiFlush()
        return Image.frombytes('RGB',(w,h),c.string_at(pixels,4*w*h),'raw','BGRX').convert('L')
    finally:
        if analysis:usp.ScriptStringFree(byref(analysis))
        gdi.DeleteDC(dc)
        if bitmap:gdi.DeleteObject(bitmap)
        if font:gdi.DeleteObject(font)


@lru_cache(maxsize=384)
def _glyph(text, size):
    if features.check('raqm'):
        fonts = Path(os.environ.get('WINDIR','C:/Windows'))/'Fonts'
        for path in (fonts/'mangalb.ttf',fonts/'Nirmala.ttc',
                     Path('/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf')):
            if not path.is_file():continue
            font = ImageFont.truetype(path,size,layout_engine=ImageFont.Layout.RAQM)
            x,y,r,b = font.getbbox(text)
            mask = Image.new('L',(r-x+24,b-y+24))
            ImageDraw.Draw(mask).text((12-x,12-y),text,font=font,fill=255)
            break
        else:
            if os.name!='nt':raise ValueError(FONT_ERROR)
            mask = _windows_mask(text,size)
    elif os.name=='nt':
        mask = _windows_mask(text,size)
    else:
        raise ValueError(FONT_ERROR)
    bounds = mask.getbbox()
    if not bounds:raise ValueError(FONT_ERROR)
    a,b,c,d = bounds
    return mask.crop((a-6,b-6,c+6,d+6))


def subtitle(group, idx, accent, layout, reveal):
    """Render one or two centered lines. Never split a syllable into glyphs."""
    for size in (70,62,54,46,40,34,28,22,18):
        masks = [_glyph(item[2],size) for item in group]
        gap = max(4,round(.15*size))
        def length(row):return sum(m.width for m in row)+gap*max(0,len(row)-1)
        lines = [masks]
        if length(masks)>818 and len(masks)>1:
            cut = min(range(1,len(masks)),key=lambda i:max(length(masks[:i]),length(masks[i:])))
            lines = [masks[:cut],masks[cut:]]
        if max(map(length,lines))<=818 and max(m.height for m in masks)<=106:break
    else:
        raise ValueError('Shorten the caption or split long words.')
    step = max(m.height for m in masks)+10
    layer = Image.new('RGBA',(900,len(lines)*step+10))
    draw = ImageDraw.Draw(layer)
    token = 0
    for row,line in enumerate(lines):
        x = (900-length(line))//2
        for mask in line:
            if reveal and token>idx:return layer
            y = 5+row*step+(step-mask.height)//2
            chip = token==idx and layout=='podcast'
            box = (x,y,x+mask.width,y+mask.height)
            if chip:
                draw.rounded_rectangle(box,radius=9,fill='#D61633')
            else:
                layer.paste('#090B0D',box,mask.filter(ImageFilter.MaxFilter(9)))
            layer.paste(accent if token==idx and not chip else 'white',box,mask)
            token+=1
            x+=mask.width+gap
    return layer
