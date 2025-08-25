import sys
import os
import subprocess
from PyQt5.QtWidgets import (
    QApplication, QWidget, QVBoxLayout, QPushButton, QLabel,
    QFileDialog, QListWidget, QHBoxLayout, QMessageBox, QProgressBar
)
from PyQt5.QtCore import Qt, QThread, pyqtSignal

# For DST rendering
from reportlab.pdfgen import canvas
from reportlab.lib.pagesizes import letter
import pyembroidery


class ConversionThread(QThread):
    progress = pyqtSignal(int)
    message = pyqtSignal(str)
    finished = pyqtSignal(bool, str)

    def __init__(self, files, output_dir):
        super().__init__()
        self.files = files
        self.output_dir = output_dir

    def run(self):
        success_count = 0
        total_files = len(self.files)

        for i, file_path in enumerate(self.files):
            try:
                self.message.emit(f"Converting {os.path.basename(file_path)}...")

                ext = os.path.splitext(file_path)[1].lower()
                if ext in ['.ai', '.eps']:
                    result = self.convert_eps_ai_to_pdf(file_path, self.output_dir)
                elif ext == '.dst':
                    result = self.convert_dst_to_pdf(file_path, self.output_dir)
                else:
                    self.message.emit(f"Unsupported file format: {ext}")
                    continue

                if result:
                    success_count += 1
                    self.message.emit(f"Successfully converted {os.path.basename(file_path)}")
                else:
                    self.message.emit(f"Failed to convert {os.path.basename(file_path)}")

                self.progress.emit(int((i + 1) / total_files * 100))

            except Exception as e:
                self.message.emit(f"Error converting {file_path}: {str(e)}")

        self.finished.emit(success_count > 0,
                           f"Conversion complete. {success_count} of {total_files} files converted successfully.")

    def find_ghostscript(self):
        """Try to locate Ghostscript executable"""
        possible_names = ["gswin64c.exe", "gswin32c.exe", "gs"]
        search_paths = os.environ.get("PATH", "").split(os.pathsep)

        # Add common Program Files locations for Windows
        search_paths.extend([
            r"C:\Program Files\gs\gs10.05.1\bin",
            r"C:\Program Files (x86)\gs\gs10.05.1\bin"
        ])

        for path in search_paths:
            for name in possible_names:
                exe_path = os.path.join(path, name)
                if os.path.exists(exe_path):
                    return exe_path
        return None

    def convert_eps_ai_to_pdf(self, input_file, output_dir):
        """Convert EPS/AI files to PDF using Ghostscript (fallback: Inkscape)"""
        try:
            output_file = os.path.join(
                output_dir,
                os.path.splitext(os.path.basename(input_file))[0] + ".pdf"
            )

            # --- First try Ghostscript ---
            gs_path = self.find_ghostscript()
            if gs_path:
                cmd = [
                    gs_path,
                    "-dNOPAUSE",
                    "-dBATCH",
                    "-dSAFER",
                    "-sDEVICE=pdfwrite",
                    f"-sOutputFile={output_file}",
                    input_file
                ]
                try:
                    result = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
                    if result.returncode == 0 and os.path.exists(output_file):
                        return True
                    else:
                        self.message.emit("Ghostscript failed, trying Inkscape...")
                except Exception as e:
                    self.message.emit(f"Ghostscript error: {str(e)}. Trying Inkscape...")

            # --- Fallback: Inkscape ---
            try:
                inkscape_cmd = [
                    "inkscape",
                    input_file,
                    "--export-type=pdf",
                    f"--export-filename={output_file}"
                ]
                result = subprocess.run(inkscape_cmd, capture_output=True, text=True, timeout=60)
                if result.returncode == 0 and os.path.exists(output_file):
                    return True
                else:
                    raise Exception(result.stderr.strip() or "Unknown Inkscape error")
            except FileNotFoundError:
                raise Exception("Neither Ghostscript nor Inkscape could be found. Please install Inkscape.")
            except Exception as e:
                raise Exception(f"Inkscape failed: {str(e)}")

        except subprocess.TimeoutExpired:
            self.message.emit(f"Conversion timed out on {os.path.basename(input_file)}")
            return False
        except Exception as e:
            self.message.emit(f"Error in EPS/AI conversion: {str(e)}")
            return False

    def convert_dst_to_pdf(self, input_file, output_dir):
        """Convert DST embroidery file to a PDF with colored thread visualization"""
        try:
            # Try to read file
            pattern = pyembroidery.read(input_file)
            if not pattern:
                raise Exception("Could not read DST file (pattern is None).")

            stitches = pattern.stitches
            threads = pattern.threadlist

            if not stitches or len(stitches) < 2:
                raise Exception("DST file has no stitches or too few points.")

            if not threads:
                self.message.emit("Warning: No thread colors found, using black only.")

            output_file = os.path.join(
                output_dir,
                os.path.splitext(os.path.basename(input_file))[0] + ".pdf"
            )

            c = canvas.Canvas(output_file, pagesize=letter)
            width, height = letter

            # Compute bounds for scaling
            xs = [x for x, y, cmd in stitches]
            ys = [y for x, y, cmd in stitches]
            min_x, max_x = min(xs), max(xs)
            min_y, max_y = min(ys), max(ys)

            scale = min(width / (max_x - min_x + 1),
                        height / (max_y - min_y + 1)) * 0.9

            c.translate(50, 50)  # margin
            c.scale(scale, scale)
            c.translate(-min_x, -min_y)

            # Start with first thread color (or black)
            thread_index = 0
            if threads and len(threads) > 0:
                t = threads[thread_index]
                current_color = (t.get_red()/255, t.get_green()/255, t.get_blue()/255)
            else:
                current_color = (0, 0, 0)

            c.setStrokeColorRGB(*current_color)
            c.setLineWidth(0.6)

            # Draw stitches
            prev_x, prev_y = stitches[0][0], stitches[0][1]

            for x, y, cmd in stitches[1:]:
                if cmd == pyembroidery.STITCH:
                    c.line(prev_x, prev_y, x, y)
                elif cmd == pyembroidery.COLOR_CHANGE and threads:
                    thread_index = min(thread_index + 1, len(threads) - 1)
                    t = threads[thread_index]
                    current_color = (t.get_red()/255, t.get_green()/255, t.get_blue()/255)
                    c.setStrokeColorRGB(*current_color)

                prev_x, prev_y = x, y

            # ✅ Add simple legend at bottom
            if threads:
                c.setFont("Helvetica", 8)
                c.setFillColorRGB(0, 0, 0)
                y_offset = -20
                for i, t in enumerate(threads):
                    c.setStrokeColorRGB(
                        t.get_red()/255, t.get_green()/255, t.get_blue()/255
                    )
                    c.setFillColorRGB(
                        t.get_red()/255, t.get_green()/255, t.get_blue()/255
                    )
                    c.rect(min_x, min_y + y_offset - (i * 12), 10, 10, fill=1, stroke=1)
                    c.setFillColorRGB(0, 0, 0)
                    c.drawString(min_x + 15, min_y + y_offset - (i * 12), f"Thread {i+1}")
            
            c.showPage()
            c.save()

            return True
        except Exception as e:
            self.message.emit(f"Error in DST conversion: {str(e)}")
            return False




class ConverterApp(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Design Format Converter")
        self.setGeometry(200, 200, 700, 500)

        layout = QVBoxLayout()

        self.label = QLabel("<h2>Design Format Converter</h2>"
                            "<p>Convert AI, EPS, and DST embroidery design files to PDF format</p>")
        self.label.setAlignment(Qt.AlignCenter)
        layout.addWidget(self.label)

        self.file_list = QListWidget()
        layout.addWidget(self.file_list)

        button_layout = QHBoxLayout()
        self.add_button = QPushButton("Add Files")
        self.remove_button = QPushButton("Remove Selected")
        self.clear_button = QPushButton("Clear All")
        button_layout.addWidget(self.add_button)
        button_layout.addWidget(self.remove_button)
        button_layout.addWidget(self.clear_button)
        layout.addLayout(button_layout)

        output_layout = QHBoxLayout()
        self.output_label = QLabel("Output Directory:")
        self.output_dir_label = QLabel(os.path.expanduser("~"))
        self.output_browse = QPushButton("Browse")
        output_layout.addWidget(self.output_label)
        output_layout.addWidget(self.output_dir_label)
        output_layout.addWidget(self.output_browse)
        layout.addLayout(output_layout)

        self.progress = QProgressBar()
        layout.addWidget(self.progress)

        self.status_label = QLabel("")
        layout.addWidget(self.status_label)

        self.convert_button = QPushButton("Convert to PDF")
        layout.addWidget(self.convert_button)

        self.setLayout(layout)

        # Connections
        self.add_button.clicked.connect(self.add_files)
        self.remove_button.clicked.connect(self.remove_selected)
        self.clear_button.clicked.connect(self.file_list.clear)
        self.output_browse.clicked.connect(self.select_output_dir)
        self.convert_button.clicked.connect(self.start_conversion)

    def add_files(self):
        files, _ = QFileDialog.getOpenFileNames(
            self, "Select Files", "", "Design Files (*.ai *.eps *.dst)"
        )
        for f in files:
            self.file_list.addItem(f)

    def remove_selected(self):
        for item in self.file_list.selectedItems():
            self.file_list.takeItem(self.file_list.row(item))

    def select_output_dir(self):
        dir_path = QFileDialog.getExistingDirectory(self, "Select Output Directory")
        if dir_path:
            self.output_dir_label.setText(dir_path)

    def start_conversion(self):
        files = [self.file_list.item(i).text() for i in range(self.file_list.count())]
        if not files:
            QMessageBox.warning(self, "No files", "Please add at least one file to convert.")
            return

        output_dir = self.output_dir_label.text()
        if not os.path.isdir(output_dir):
            QMessageBox.warning(self, "Invalid directory", "Please select a valid output directory.")
            return

        self.thread = ConversionThread(files, output_dir)
        self.thread.progress.connect(self.progress.setValue)
        self.thread.message.connect(self.status_label.setText)
        self.thread.finished.connect(self.conversion_finished)
        self.thread.start()

    def conversion_finished(self, success, message):
        QMessageBox.information(self, "Conversion Finished", message)


if __name__ == "__main__":
    app = QApplication(sys.argv)
    window = ConverterApp()
    window.show()
    sys.exit(app.exec_())
