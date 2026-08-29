#!/usr/bin/env python3
"""Convert SVG figures to PDF for paper inclusion."""

import os
import sys
try:
    from svglib.svglib import svg2rlg
    from reportlab.graphics import renderPDF
except ImportError:
    print("Installing svglib...")
    import subprocess
    subprocess.check_call([sys.executable, "-m", "pip", "install", "svglib"])
    from svglib.svglib import svg2rlg
    from reportlab.graphics import renderPDF

scenarios = ['baseline', 'dos', 'delay', 'combined']
figures = [
    'fig1-bhot-vs-depletion',
    'fig2-heavy-vs-thin',
    'fig3-hotpool-timeseries',
    'fig4-coldpool',
    'fig5-wdm-modes',
    'fig6-dos-hitrate',
    'fig7-delay-detection',
    'fig8-dashboard',
]

converted = []
for scenario in scenarios:
    src_dir = f'figures_{scenario}'
    dst_dir = f'figures_{scenario}_pdf'
    os.makedirs(dst_dir, exist_ok=True)
    
    for fig in figures:
        svg_path = os.path.join(src_dir, f'{fig}.svg')
        pdf_path = os.path.join(dst_dir, f'{fig}.pdf')
        if os.path.exists(svg_path):
            drawing = svg2rlg(svg_path)
            renderPDF.drawToFile(drawing, pdf_path)
            converted.append(pdf_path)
            print(f'  Converted: {pdf_path} ({os.path.getsize(pdf_path)} bytes)')

print(f'\nTotal: {len(converted)} PDFs generated')
