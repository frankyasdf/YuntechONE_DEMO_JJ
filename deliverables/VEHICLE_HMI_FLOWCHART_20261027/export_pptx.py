"""Export both flowchart pages as editable PowerPoint shapes for Canva import."""

from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_AUTO_SHAPE_TYPE, MSO_CONNECTOR
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Inches, Pt

from build_diagram import BLUE, HEIGHT, INK, MUTED, OUT, PAGES, WIDTH


def unit(value):
    return Inches(value / 100)


def color(value):
    return RGBColor.from_string(value.lstrip("#"))


def textbox(slide, x, y, w, h, lines, size=20, bold=False, ink=INK):
    shape = slide.shapes.add_textbox(unit(x), unit(y), unit(w), unit(h))
    frame = shape.text_frame
    frame.word_wrap = False
    frame.margin_left = frame.margin_right = 0
    frame.margin_top = frame.margin_bottom = 0
    frame.vertical_anchor = MSO_ANCHOR.MIDDLE
    for index, value in enumerate(lines):
        para = frame.paragraphs[0] if index == 0 else frame.add_paragraph()
        para.text = value
        para.alignment = PP_ALIGN.CENTER
        para.space_before = para.space_after = Pt(0)
        para.line_spacing = Pt(19.44)
        for run in para.runs:
            run.font.name = "Noto Sans CJK TC"
            run.font.size = Pt((size if index == 0 else 16) * .72)
            run.font.bold = bold if index == 0 else False
            run.font.color.rgb = color(ink)
            east_asian = OxmlElement("a:ea")
            east_asian.set("typeface", "Noto Sans CJK TC")
            run._r.get_or_add_rPr().append(east_asian)
    return shape


def main():
    presentation = Presentation()
    presentation.slide_width, presentation.slide_height = unit(WIDTH), unit(HEIGHT)
    types = {"rect": MSO_AUTO_SHAPE_TYPE.RECTANGLE,
             "round": MSO_AUTO_SHAPE_TYPE.ROUNDED_RECTANGLE,
             "diamond": MSO_AUTO_SHAPE_TYPE.DIAMOND,
             "input": MSO_AUTO_SHAPE_TYPE.PARALLELOGRAM}
    for page in PAGES:
        slide = presentation.slides.add_slide(presentation.slide_layouts[6])
        slide.background.fill.solid()
        slide.background.fill.fore_color.rgb = color("#FFFFFF")
        for edge in page["edges"]:
            for index, (start, end) in enumerate(zip(edge["points"], edge["points"][1:])):
                connector = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT,
                    unit(start[0]), unit(start[1]), unit(end[0]), unit(end[1]))
                connector.line.color.rgb = color(INK)
                connector.line.width = Pt(1.15)
                if index == len(edge["points"]) - 2:
                    arrow = OxmlElement("a:tailEnd")
                    arrow.set("type", "triangle")
                    arrow.set("w", "sm")
                    arrow.set("len", "sm")
                    connector.line._get_or_add_ln().append(arrow)
        for n in page["nodes"]:
            shape = slide.shapes.add_shape(types[n["shape"]],
                unit(n["x"]), unit(n["y"]), unit(n["w"]), unit(n["h"]))
            shape.name = n["id"]
            shape.fill.solid()
            shape.fill.fore_color.rgb = color("#EAF3FC" if n["accent"] else "#FFFFFF")
            shape.line.color.rgb = color(BLUE if n["accent"] else INK)
            shape.line.width = Pt(1.15)
            textbox(slide, n["x"]+5, n["y"], n["w"]-10, n["h"],
                    [n["title"], *n["lines"]], bold=True)
        textbox(slide, 50, 20, 1360, 42, [page["title"]], 29, True)
        textbox(slide, 50, 69, 1360, 25, [page["subtitle"]], 16, ink=MUTED)
        for e in page["edges"]:
            if e["label"]:
                x, y = e["label_at"]
                textbox(slide, x-130, y-12, 260, 24, [e["label"]], 15)
        for i, note in enumerate(page["notes"]):
            textbox(slide, 50, 1013+i*25, 1360, 25, [note], 14, ink=MUTED)
    path = OUT / "vehicle_hmi_wtl_flowchart_editable.pptx"
    presentation.save(path)
    print(path)
    print("slides:", len(presentation.slides), "editable shapes:",
          sum(len(slide.shapes) for slide in presentation.slides))


if __name__ == "__main__":
    main()
