from __future__ import annotations

from pathlib import Path
import queue
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

from .core import PROFILES, compress_pdf, default_output_path, human_size


class PdfCompressorApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("PDF Compressor")
        self.geometry("760x520")
        self.minsize(680, 460)

        self.input_var = tk.StringVar()
        self.output_var = tk.StringVar()
        self.profile_var = tk.StringVar(value="ebook")
        self.backend_var = tk.StringVar(value="auto")
        self.target_enabled_var = tk.BooleanVar(value=False)
        self.target_mb_var = tk.StringVar(value="3")
        self.status_var = tk.StringVar(value="Ready")
        self.log_queue: queue.Queue[str] = queue.Queue()

        self._build_widgets()
        self.after(100, self._drain_log_queue)

    def _build_widgets(self) -> None:
        root = ttk.Frame(self, padding=16)
        root.pack(fill=tk.BOTH, expand=True)

        title = ttk.Label(root, text="PDF Compressor", font=("Segoe UI", 18, "bold"))
        title.grid(row=0, column=0, columnspan=3, sticky="w", pady=(0, 14))

        ttk.Label(root, text="Input PDF").grid(row=1, column=0, sticky="w")
        ttk.Entry(root, textvariable=self.input_var).grid(row=2, column=0, columnspan=2, sticky="ew", pady=(4, 10))
        ttk.Button(root, text="Browse...", command=self._browse_input).grid(row=2, column=2, sticky="ew", padx=(8, 0), pady=(4, 10))

        ttk.Label(root, text="Output PDF").grid(row=3, column=0, sticky="w")
        ttk.Entry(root, textvariable=self.output_var).grid(row=4, column=0, columnspan=2, sticky="ew", pady=(4, 10))
        ttk.Button(root, text="Save As...", command=self._browse_output).grid(row=4, column=2, sticky="ew", padx=(8, 0), pady=(4, 10))

        options = ttk.LabelFrame(root, text="Options", padding=12)
        options.grid(row=5, column=0, columnspan=3, sticky="ew", pady=(4, 12))
        options.columnconfigure(1, weight=1)
        options.columnconfigure(3, weight=1)

        ttk.Label(options, text="Profile").grid(row=0, column=0, sticky="w")
        ttk.Combobox(
            options,
            textvariable=self.profile_var,
            values=sorted(PROFILES),
            state="readonly",
            width=14,
        ).grid(row=0, column=1, sticky="w", padx=(8, 24))

        ttk.Label(options, text="Backend").grid(row=0, column=2, sticky="w")
        ttk.Combobox(
            options,
            textvariable=self.backend_var,
            values=["auto", "ghostscript", "python"],
            state="readonly",
            width=14,
        ).grid(row=0, column=3, sticky="w", padx=(8, 0))

        ttk.Checkbutton(
            options,
            text="Try to keep under",
            variable=self.target_enabled_var,
        ).grid(row=1, column=0, sticky="w", pady=(12, 0))
        ttk.Entry(options, textvariable=self.target_mb_var, width=8).grid(row=1, column=1, sticky="w", padx=(8, 0), pady=(12, 0))
        ttk.Label(options, text="MB").grid(row=1, column=1, sticky="w", padx=(76, 0), pady=(12, 0))

        self.compress_button = ttk.Button(root, text="Compress PDF", command=self._start_compression)
        self.compress_button.grid(row=6, column=0, sticky="w", pady=(0, 10))

        ttk.Label(root, textvariable=self.status_var).grid(row=6, column=1, columnspan=2, sticky="e", pady=(0, 10))

        self.log_text = tk.Text(root, height=12, wrap="word", state="disabled")
        self.log_text.grid(row=7, column=0, columnspan=3, sticky="nsew")
        scrollbar = ttk.Scrollbar(root, command=self.log_text.yview)
        scrollbar.grid(row=7, column=3, sticky="ns")
        self.log_text.configure(yscrollcommand=scrollbar.set)

        root.columnconfigure(0, weight=1)
        root.columnconfigure(1, weight=1)
        root.rowconfigure(7, weight=1)

    def _browse_input(self) -> None:
        path = filedialog.askopenfilename(filetypes=[("PDF files", "*.pdf"), ("All files", "*.*")])
        if not path:
            return
        self.input_var.set(path)
        if not self.output_var.get().strip():
            self.output_var.set(str(default_output_path(path)))

    def _browse_output(self) -> None:
        initial = self.output_var.get().strip()
        path = filedialog.asksaveasfilename(
            defaultextension=".pdf",
            initialfile=Path(initial).name if initial else "compressed.pdf",
            filetypes=[("PDF files", "*.pdf"), ("All files", "*.*")],
        )
        if path:
            self.output_var.set(path)

    def _start_compression(self) -> None:
        input_path = self.input_var.get().strip()
        output_path = self.output_var.get().strip()
        if not input_path:
            messagebox.showwarning("Missing input", "Please select an input PDF.")
            return
        if not output_path:
            output_path = str(default_output_path(input_path))
            self.output_var.set(output_path)

        target_mb = None
        if self.target_enabled_var.get():
            try:
                target_mb = float(self.target_mb_var.get())
                if target_mb <= 0:
                    raise ValueError
            except ValueError:
                messagebox.showwarning("Invalid target", "Target MB must be a positive number.")
                return

        self.compress_button.configure(state="disabled")
        self.status_var.set("Compressing...")
        self._clear_log()

        worker = threading.Thread(
            target=self._compress_worker,
            args=(input_path, output_path, self.profile_var.get(), self.backend_var.get(), target_mb),
            daemon=True,
        )
        worker.start()

    def _compress_worker(
        self,
        input_path: str,
        output_path: str,
        profile: str,
        backend: str,
        target_mb: float | None,
    ) -> None:
        try:
            result = compress_pdf(
                input_path,
                output_path,
                profile=profile,
                backend=backend,
                target_mb=target_mb,
                log=self._queue_log,
            )
            self._queue_log("")
            self._queue_log(f"Done: {result.output_path}")
            self._queue_log(f"Backend: {result.backend}")
            self._queue_log(f"Original: {human_size(result.original_bytes)}")
            self._queue_log(f"Compressed: {human_size(result.compressed_bytes)}")
            self._queue_log(f"Ratio: {result.ratio:.1%}")
            self.log_queue.put("__SUCCESS__")
        except Exception as exc:
            self._queue_log(f"Error: {exc}")
            self.log_queue.put("__ERROR__")

    def _queue_log(self, message: str) -> None:
        self.log_queue.put(message)

    def _drain_log_queue(self) -> None:
        try:
            while True:
                message = self.log_queue.get_nowait()
                if message == "__SUCCESS__":
                    self.status_var.set("Done")
                    self.compress_button.configure(state="normal")
                    messagebox.showinfo("Compression complete", "PDF compression finished.")
                elif message == "__ERROR__":
                    self.status_var.set("Error")
                    self.compress_button.configure(state="normal")
                    messagebox.showerror("Compression failed", "PDF compression failed. See log for details.")
                else:
                    self._append_log(message)
        except queue.Empty:
            pass
        self.after(100, self._drain_log_queue)

    def _append_log(self, message: str) -> None:
        self.log_text.configure(state="normal")
        self.log_text.insert(tk.END, message + "\n")
        self.log_text.see(tk.END)
        self.log_text.configure(state="disabled")

    def _clear_log(self) -> None:
        self.log_text.configure(state="normal")
        self.log_text.delete("1.0", tk.END)
        self.log_text.configure(state="disabled")


def main() -> None:
    app = PdfCompressorApp()
    app.mainloop()

