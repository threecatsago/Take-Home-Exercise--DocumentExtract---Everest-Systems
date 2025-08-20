"""
PDF Overlay Highlighter - Add highlights on top of original PDF
Uses PyPDF2 to overlay highlights on existing PDF content
"""

import json
from pathlib import Path
from typing import Dict, List, Any, Optional
from reportlab.pdfgen import canvas
from reportlab.lib.colors import Color
from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
import io
from PyPDF2 import PdfReader, PdfWriter
from reportlab.pdfgen import canvas


class PDFOverlayHighlighter:
    """PDF overlay highlighter that preserves original content"""
    
    def __init__(self, original_pdf_path: str):
        self.original_pdf_path = Path(original_pdf_path)
        self.highlight_colors = {
            "invoice_id": Color(1, 1, 0, alpha=0.3),      # Yellow
            "due_date": Color(0, 1, 0, alpha=0.3),        # Green
            "total_amount": Color(1, 0, 0, alpha=0.3),    # Red
            "company": Color(0, 0, 1, alpha=0.3),         # Blue
            "contact": Color(1, 0, 1, alpha=0.3),         # Magenta
            "description": Color(0, 1, 1, alpha=0.3),     # Cyan
        }
        
        # Try to register a font
        try:
            pdfmetrics.registerFont(TTFont('Arial', 'Arial.ttf'))
            self.font_name = 'Arial'
        except:
            self.font_name = 'Helvetica'
    
    def create_overlay_pdf(self, highlight_info: List[Dict[str, Any]], output_path: str) -> str:
        """
        Create a PDF with highlights overlaid on the original PDF
        """
        try:
            # Read original PDF
            reader = PdfReader(str(self.original_pdf_path))
            writer = PdfWriter()
            
            # Process each page
            for page_num in range(len(reader.pages)):
                original_page = reader.pages[page_num]
                
                # Get page dimensions
                page_box = original_page.mediabox
                page_width = float(page_box.width)
                page_height = float(page_box.height)
                
                # Create overlay with highlights for this page
                page_highlights = [h for h in highlight_info if h["page_idx"] == page_num]
                overlay_pdf = self._create_highlight_overlay(page_highlights, page_width, page_height, page_num)
                
                if overlay_pdf:
                    # Read the overlay PDF
                    overlay_reader = PdfReader(io.BytesIO(overlay_pdf))
                    if len(overlay_reader.pages) > 0:
                        overlay_page = overlay_reader.pages[0]
                        # Merge original page with overlay
                        original_page.merge_page(overlay_page)
                
                writer.add_page(original_page)
            
            # Write the final PDF
            with open(output_path, 'wb') as output_file:
                writer.write(output_file)
            
            return output_path
            
        except Exception as e:
            print(f"Error creating overlay PDF: {e}")
            import traceback
            traceback.print_exc()
            return ""
    
    def _create_highlight_overlay(self, highlights: List[Dict], page_width: float, page_height: float, page_num: int) -> bytes:
        """
        Create a transparent overlay PDF with highlights for a single page
        """
        try:
            if not highlights:
                return b""
            # Create a BytesIO buffer
            buffer = io.BytesIO()
            
            # Create canvas with the same dimensions as the original page
            c = canvas.Canvas(buffer, pagesize=(page_width, page_height))
            
            # Add highlights (convert coordinates: layout uses top-left origin; PDF uses bottom-left)
            for highlight in highlights:
                field_name = highlight["field_name"]
                bbox = highlight["bbox"]
                confidence = highlight["confidence"]
                
                # Get color for this field
                color = self.highlight_colors.get(field_name, Color(0.8, 0.8, 0.8, alpha=0.3))
                
                # Convert y to PDF coordinate space
                x = float(bbox["x1"]) 
                y_top = float(bbox["y1"]) 
                x2 = float(bbox["x2"]) 
                y_bottom = float(bbox["y2"]) 
                rect_height = y_bottom - y_top
                # PDF y origin at bottom-left
                y_pdf = page_height - y_bottom

                # Draw semi-transparent highlight rectangle
                c.setFillColor(color)
                c.rect(x, y_pdf, 
                      x2 - x, rect_height, 
                      fill=1, stroke=0)
                
                # Add a subtle border
                c.setStrokeColorRGB(0, 0, 0)
                c.setLineWidth(0.5)
                c.rect(x, y_pdf, 
                      x2 - x, rect_height, 
                      fill=0, stroke=1)
                
                # Add small label (optional, can be made smaller or removed)
                if confidence > 0.8:  # Only show labels for high confidence
                    self._add_small_label(c, {"x1": x, "y_pdf": y_pdf, "x2": x2, "height": rect_height}, field_name, confidence)
            
            # Add legend only on first page
            if page_num == 0 and highlights:
                self._add_legend(c, page_width, page_height)
            
            # finalize page
            c.showPage()
            c.save()
            
            # Get the PDF bytes
            buffer.seek(0)
            return buffer.getvalue()
            
        except Exception as e:
            print(f"Error creating highlight overlay: {e}")
            return b""
    
    def _add_small_label(self, canvas_obj, bbox: Dict, field_name: str, confidence: float):
        """
        Add a small, unobtrusive label
        """
        try:
            # Position label at top-right corner of highlight
            label_x = bbox["x2"] - 5
            label_y = bbox["y_pdf"] + bbox["height"] + 2
            
            # Use small font
            canvas_obj.setFont(self.font_name, 6)
            
            # Create abbreviated label
            field_abbrev = {
                "invoice_id": "ID",
                "due_date": "DATE",
                "total_amount": "AMT",
                "company": "CO",
                "contact": "CONT",
                "description": "DESC"
            }
            
            label_text = field_abbrev.get(field_name, field_name[:3].upper())
            
            # Draw small background
            text_width = canvas_obj.stringWidth(label_text, self.font_name, 6)
            canvas_obj.setFillColorRGB(1, 1, 1)
            canvas_obj.rect(label_x - text_width - 2, label_y - 1, text_width + 4, 8, fill=1)
            
            # Draw text
            canvas_obj.setFillColorRGB(0, 0, 0)
            canvas_obj.drawString(label_x - text_width, label_y, label_text)
            
        except Exception as e:
            print(f"Error adding label: {e}")
    
    def _add_legend(self, canvas_obj, page_width: float, page_height: float):
        """
        Add a compact legend
        """
        try:
            legend_x = page_width - 150
            legend_y = 50  # Bottom right
            
            # Draw legend background
            canvas_obj.setFillColorRGB(1, 1, 1)
            canvas_obj.setStrokeColorRGB(0, 0, 0)
            canvas_obj.rect(legend_x, legend_y, 140, 60, fill=1, stroke=1)
            
            # Add title
            canvas_obj.setFont(self.font_name, 8)
            canvas_obj.setFillColorRGB(0, 0, 0)
            canvas_obj.drawString(legend_x + 5, legend_y + 50, "Highlight Legend:")
            
            # Add color items (compact)
            field_names = ["invoice_id", "due_date", "total_amount", "company", "contact", "description"]
            colors = [self.highlight_colors[name] for name in field_names]
            labels = ["ID", "Date", "Amount", "Company", "Contact", "Desc"]
            
            for i, (field_name, color, label) in enumerate(zip(field_names, colors, labels)):
                x_offset = (i % 3) * 45
                y_offset = 35 - (i // 3) * 15
                
                # Draw small color box
                canvas_obj.setFillColor(color)
                canvas_obj.rect(legend_x + 5 + x_offset, legend_y + y_offset, 8, 8, fill=1)
                canvas_obj.setStrokeColorRGB(0, 0, 0)
                canvas_obj.rect(legend_x + 5 + x_offset, legend_y + y_offset, 8, 8, fill=0, stroke=1)
                
                # Draw label
                canvas_obj.setFillColorRGB(0, 0, 0)
                canvas_obj.setFont(self.font_name, 6)
                canvas_obj.drawString(legend_x + 15 + x_offset, legend_y + y_offset + 2, label)
                
        except Exception as e:
            print(f"Error adding legend: {e}")


def create_overlay_highlighted_pdf(original_pdf_path: str, highlight_info: List[Dict[str, Any]], 
                                 output_path: str = None) -> str:
    """
    Create a PDF with highlights overlaid on the original PDF
    
    Args:
        original_pdf_path: Path to original PDF
        highlight_info: List of highlight information
        output_path: Output PDF path (optional)
    
    Returns:
        Path to created PDF
    """
    if output_path is None:
        original_name = Path(original_pdf_path).stem
        output_path = f"{original_name}_highlighted.pdf"
    
    highlighter = PDFOverlayHighlighter(original_pdf_path)
    result_path = highlighter.create_overlay_pdf(highlight_info, output_path)
    
    return result_path