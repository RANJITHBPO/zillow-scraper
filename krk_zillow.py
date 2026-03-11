import os
import time
import random
import threading
import math
import colorsys
import pandas as pd
from bs4 import BeautifulSoup
import tkinter as tk
from tkinter import filedialog, messagebox, END, ttk
from PIL import Image, ImageTk
import undetected_chromedriver as uc
from selenium.webdriver.common.by import By

# ========== CONFIG ==========
ICON_PATH = r"C:\Users\smart\DSP\BPO_DATA_PROCESSORS.ico"
AUTOSAVE_DIR = "autosaves"
os.makedirs(AUTOSAVE_DIR, exist_ok=True)

# ========== UTILITIES ==========
def unique_stable(seq):
    seen, out = set(), []
    for x in seq:
        if x not in seen:
            seen.add(x)
            out.append(x)
    return out

def autosave(filename, lines):
    if not lines:
        return
    file = os.path.join(AUTOSAVE_DIR, filename)
    with open(file, "a", encoding="utf-8") as f:
        for line in lines:
            f.write(line.strip() + "\n")

def is_captcha_present(driver):
    page_text = driver.page_source
    return (
        "Press & Hold to confirm you are a human" in page_text
        or "captcha" in page_text.lower()
        or "please verify you are a human" in page_text.lower()
    )

def wait_until_captcha_gone(driver, max_wait=900):
    waited = 0
    while is_captcha_present(driver):
        time.sleep(2)
        waited += 2
        if waited >= max_wait:
            raise Exception("CAPTCHA wait timeout exceeded (15 min).")

def get_total_pages(driver):
    soup = BeautifulSoup(driver.page_source, "html.parser")
    for el in soup.find_all("nav"):
        page_links = [a.text for a in el.find_all("a") if a.text.strip().isdigit()]
        if page_links:
            return max([int(pg.strip()) for pg in page_links])
    import re
    txt = soup.get_text()
    match = re.search(r'(\d{1,3}(?:,\d{3})*)\s+agents? found', txt)
    if match:
        total_agents = int(match.group(1).replace(",", ""))
        return (total_agents // 15) + (1 if total_agents % 15 else 0)
    return 1

def get_agent_urls_from_page(driver):
    soup = BeautifulSoup(driver.page_source, "html.parser")
    return [
        a['href']
        for a in soup.find_all("a", href=True, role="link")
        if a['href'].startswith("https://www.zillow.com/profile/")
    ]

# ========== MODERN 3D ANIMATED BACKGROUND ==========
class NeuralNetworkBackground(tk.Canvas):
    def __init__(self, master, width, height, num_nodes=70):
        super().__init__(master, width=width, height=height, bg="#f0f8ff", highlightthickness=0)
        self.width, self.height, self.num_nodes = width, height, num_nodes
        self.nodes, self.frame = [], 0
        self.create_nodes()
        self.place(x=0, y=0, relwidth=1, relheight=1)
        self.tk.call("lower", self._w)
        self.animate()
    def create_nodes(self):
        for _ in range(self.num_nodes):
            x = random.uniform(0, self.width)
            y = random.uniform(0, self.height)
            dx = random.choice([-1, 1]) * random.uniform(0.2, 0.8)
            dy = random.choice([-1, 1]) * random.uniform(0.2, 0.8)
            depth = random.uniform(0.5, 1.6)
            hue = random.uniform(0.52, 0.67)
            self.nodes.append([x, y, dx, dy, depth, hue])
    def animate(self):
        self.delete("all")
        self.create_rectangle(0, 0, self.width, self.height, fill="#f9fdff", outline="")
        for i, node in enumerate(self.nodes):
            x, y, dx, dy, depth, hue = node
            x += dx
            y += dy
            if x < 0 or x > self.width:
                dx = -dx
            if y < 0 or y > self.height:
                dy = -dy
            self.nodes[i] = [x, y, dx, dy, depth, hue]
            r, g, b = [int(c * 255) for c in colorsys.hsv_to_rgb(hue, 0.6, 1)]
            radius = 2 + 3 * depth * (0.6 + 0.4 * math.sin(self.frame / 10 + i))
            color = f"#{r:02x}{g:02x}{b:02x}"
            self.create_oval(x - radius, y - radius, x + radius, y + radius, fill=color, outline="")
        for i in range(self.num_nodes):
            for j in range(i + 1, self.num_nodes):
                x1, y1 = self.nodes[i][:2]
                x2, y2 = self.nodes[j][:2]
                dist = math.hypot(x2 - x1, y2 - y1)
                if dist < 120:
                    alpha = max(0, 1 - dist / 120)
                    r, g, b = [int(c * 255) for c in colorsys.hsv_to_rgb(self.nodes[i][5], 0.4, 1)]
                    line_color = f"#{r:02x}{g:02x}{b:02x}"
                    self.create_line(x1, y1, x2, y2, fill=line_color, width=1)
        self.frame += 1
        self.after(33, self.animate)

# ========== BUTTON STYLE ==========
def style_button(btn, bg="#89cff0", fg="#001f3f", hover_bg="#5dade2"):
    btn.configure(bg=bg, fg=fg, activebackground=hover_bg,
                  bd=0, relief="flat", padx=10, pady=6,
                  highlightthickness=0, font=("Segoe UI", 10, "bold"))
    btn.bind("<Enter>", lambda e: btn.configure(bg=hover_bg))
    btn.bind("<Leave>", lambda e: btn.configure(bg=bg))

# ========== THREADS ==========
class UrlExtractThread(threading.Thread):
    def __init__(self, cities_file, gui_callback, on_progress, on_finish):
        super().__init__(daemon=True)
        self.cities_file = cities_file
        self.gui_callback = gui_callback
        self.on_progress = on_progress
        self.on_finish = on_finish
    def run(self):
        outlist = []
        try:
            with open(self.cities_file, "r", encoding="utf8") as f:
                cities = [line.strip().replace(" ", "-") for line in f if line.strip()]
                total_cities = len(cities)
        except Exception as e:
            messagebox.showerror("Error", f"Could not read cities file:\n{e}")
            self.on_finish([])
            return
        done_cities = 0
        for city in cities:
            try:
                options = uc.ChromeOptions()
                options.add_argument('--disable-blink-features=AutomationControlled')
                options.add_argument('--window-size=1280,800')
                driver = uc.Chrome(options=options, headless=False)
                url_template = f"https://www.zillow.com/professionals/real-estate-agent-reviews/{city}/?page={{}}"
                driver.get(url_template.format(1))
                time.sleep(random.uniform(3.5, 5.5))
                if is_captcha_present(driver):
                    messagebox.showinfo("CAPTCHA Detected", f"CAPTCHA for {city}!\nSolve in browser, then click OK.")
                    wait_until_captcha_gone(driver, max_wait=900)
                total_pages = get_total_pages(driver)
                city_urls = set()
                for page_num in range(1, total_pages + 1):
                    driver.get(url_template.format(page_num))
                    time.sleep(random.uniform(2.0, 4.0))
                    if is_captcha_present(driver):
                        messagebox.showinfo("CAPTCHA Detected", f"CAPTCHA for {city} page {page_num}!\nSolve, then click OK.")
                        wait_until_captcha_gone(driver, max_wait=900)
                    urls = get_agent_urls_from_page(driver)
                    for u in urls:
                        city_urls.add(u.strip())
                    time.sleep(random.uniform(1, 2.3))
                driver.quit()
                outlist.extend(sorted(city_urls))
                autosave("urls_autosave.txt", sorted(city_urls))
                self.gui_callback(city, sorted(city_urls))
            except Exception as ex:
                messagebox.showerror("Error", f"[{city}] Error: {ex}")
                continue
            done_cities += 1
            percent = int((done_cities / total_cities) * 100)
            self.on_progress(percent)
        self.on_finish(unique_stable(outlist))

class EmailExtractThread(threading.Thread):
    def __init__(self, urls, on_progress, on_finish):
        super().__init__(daemon=True)
        self.urls = urls
        self.on_progress = on_progress
        self.on_finish = on_finish
    def run(self):
        emails, failed = [], []
        options = uc.ChromeOptions()
        options.add_argument("--disable-blink-features=AutomationControlled")
        driver = uc.Chrome(options=options, headless=False)
        total = len(self.urls)
        for i, url in enumerate(self.urls, start=1):
            try:
                driver.get(url)
                time.sleep(random.uniform(2.5, 4.5))
                if is_captcha_present(driver):
                    messagebox.showinfo("CAPTCHA Detected", "Solve CAPTCHA in Chrome, then click OK.")
                    wait_until_captcha_gone(driver, max_wait=180)
                email = None
                for _ in range(24):
                    links = driver.find_elements(By.CSS_SELECTOR, "a[href^='mailto:']")
                    if links:
                        email = links[0].get_attribute("href").replace("mailto:", "").strip()
                        break
                    time.sleep(0.5)
                if email:
                    emails.append(email)
                    autosave("emails_autosave.txt", [email])
                else:
                    failed.append(url)
            except Exception:
                failed.append(url)
            progress = int((i / total) * 100)
            self.on_progress(progress)
        driver.quit()
        self.on_finish(unique_stable(emails), unique_stable(failed))

# ========== PANELS ==========
class UrlExtractorPanel(tk.LabelFrame):
    def __init__(self, parent, **kwargs):
        super().__init__(parent, text="Task 1: Zillow Agent Profile URL Extractor", font=("Segoe UI", 13, "bold"), bg="#e1ebff", **kwargs)
        self.file = None
        self.url_list = []
        self.set_url_consumer(None)
        f = tk.Frame(self, bg="#f5f8ff")
        f.pack(anchor="w", pady=3)
        tk.Label(f, text="Upload city/town list TXT:", font=("Segoe UI", 11), bg="#f5f8ff").pack(side="left", padx=3)
        btn1 = tk.Button(f, text="Upload TXT", command=self.upload_file); style_button(btn1); btn1.pack(side="left", padx=5)
        btn2 = tk.Button(f, text="Start Extract", command=self.start_scrape, width=14); style_button(btn2); btn2.pack(side="left", padx=8)
        self.progress = ttk.Progressbar(self, length=300, mode="determinate")
        self.progress.pack(pady=4)
        self.percent_label = tk.Label(self, text="Progress: 0%", bg="#f5f8ff")
        self.percent_label.pack()
        sub = tk.Frame(self, bg="#f5f8ff")
        sub.pack(anchor="w", pady=2)
        for text, cmd in [("Copy URLs", self.copy_results), ("Save as TXT", self.save_txt),
                          ("Save as CSV", self.save_csv), ("Send to Email Extractor", self.send_to_email_extractor)]:
            b = tk.Button(sub, text=text, command=cmd); style_button(b); b.pack(side="left", padx=3)
        tk.Label(self, text="Extracted Zillow agent profile URLs (select/copy as needed):", bg="#f5f8ff").pack(anchor="w", padx=3)
        self.result_text = tk.Text(self, wrap="none", width=80, height=24)
        self.result_text.pack(fill="both", expand=True, padx=5, pady=5)
    def set_url_consumer(self, func):
        self.url_consumer = func
    def upload_file(self):
        f = filedialog.askopenfilename(title="Choose txt file", filetypes=[("Text Files", "*.txt")])
        if f:
            self.file = f
    def start_scrape(self):
        if not self.file:
            messagebox.showerror("Error", "Upload a city/town file first!")
            return
        self.progress['value'] = 0
        self.percent_label.config(text="Progress: 0%")
        self.result_text.delete("1.0", END)
        self.url_list = []
        self._thread = UrlExtractThread(self.file, self.update_results, self.progress_update, self.finish_scrape)
        self._thread.start()
    def update_results(self, city, urls):
        self.result_text.insert(END, "\n".join(urls) + "\n")
        self.result_text.see(END)
    def progress_update(self, percent):
        self.progress['value'] = percent
        self.percent_label.config(text=f"Progress: {percent}%")
    def finish_scrape(self, url_list):
        self.url_list = url_list
        messagebox.showinfo("Done", f"Finished! {len(self.url_list)} unique URLs extracted.")
    def copy_results(self):
        urls = self.result_text.get("1.0", END).strip()
        if urls:
            self.clipboard_clear()
            self.clipboard_append(urls)
    def save_txt(self):
        urls = self.result_text.get("1.0", END).strip()
        if not urls: return
        file = filedialog.asksaveasfilename(defaultextension=".txt")
        if file:
            with open(file, "w", encoding="utf-8") as f:
                f.write(urls + "\n")
    def save_csv(self):
        urls = self.result_text.get("1.0", END).strip()
        if not urls: return
        file = filedialog.asksaveasfilename(defaultextension=".csv")
        if file:
            pd.DataFrame({"profile_url": urls.splitlines()}).to_csv(file, index=False)
    def send_to_email_extractor(self):
        urls = self.result_text.get("1.0", END).strip().splitlines()
        if hasattr(self, 'url_consumer') and self.url_consumer and urls:
            self.url_consumer(list(set(urls)))

class EmailExtractorPanel(tk.LabelFrame):
    def __init__(self, parent, **kwargs):
        super().__init__(parent, text="Task 2: Zillow Email Extractor", font=("Segoe UI", 13, "bold"), bg="#e1ebff", **kwargs)
        self.success = []
        self.failed = []
        f = tk.Frame(self, bg="#f5f8ff")
        f.pack(anchor="w", pady=2)
        for text, cmd in [("Paste URLs", self.paste_urls), ("Load URL TXT file", self.load_url_file),
                          ("Start Email Extraction", self.start_scraping)]:
            b = tk.Button(f, text=text, command=cmd); style_button(b); b.pack(side="left", padx=3)
        self.progress = ttk.Progressbar(self, length=300, mode="determinate")
        self.progress.pack(pady=4)
        self.percent_label = tk.Label(self, text="Progress: 0%", bg="#f5f8ff")
        self.percent_label.pack()
        sub = tk.Frame(self, bg="#f5f8ff")
        sub.pack(anchor="w", pady=2)
        for text, cmd in [("Copy Emails", self.copy_emails), ("Save Emails (.txt)", self.save_emails_txt),
                          ("Save Emails (.csv)", self.save_emails_csv), ("Save Failed (.txt)", self.save_failed_txt),
                          ("Save Failed (.csv)", self.save_failed_csv)]:
            b = tk.Button(sub, text=text, command=cmd); style_button(b); b.pack(side="left", padx=3)
        tk.Label(self, text="Extracted Emails:", bg="#f5f8ff").pack(anchor="w", padx=3)
        self.result_text = tk.Text(self, wrap="none", width=80, height=24)
        self.result_text.pack(fill="both", expand=True, padx=5, pady=5)
    def load_urls(self, url_list):
        self.result_text.delete("1.0", END)
        self.result_text.insert(END, "\n".join(url_list))
    def paste_urls(self):
        try:
            txt = self.clipboard_get()
            if txt:
                self.result_text.delete("1.0", END)
                self.result_text.insert(END, txt)
        except Exception:
            pass
    def load_url_file(self):
        f = filedialog.askopenfilename(title="Choose URLs txt file", filetypes=[("Text files", "*.txt")])
        if f:
            with open(f, "r", encoding="utf-8") as file:
                lines = file.read()
            self.result_text.delete("1.0", END)
            self.result_text.insert(END, lines.strip())
    def start_scraping(self):
        urls = [u.strip() for u in self.result_text.get("1.0", END).splitlines() if u.strip()]
        if not urls:
            messagebox.showerror("Error", "Paste or load some Zillow URLs first!")
            return
        self.result_text.delete("1.0", END)
        self.progress['value'] = 0
        self.percent_label.config(text="Progress: 0%")
        self.success = []
        self.failed = []
        self._thread = EmailExtractThread(urls, self.progress_update, self.finish_scrape)
        self._thread.start()
    def progress_update(self, percent):
        self.progress['value'] = percent
        self.percent_label.config(text=f"Progress: {percent}%")
    def finish_scrape(self, emails, failed):
        self.success = emails
        self.failed = failed
        self.result_text.delete("1.0", END)
        for e in emails:
            self.result_text.insert(END, f"{e}\n")
        messagebox.showinfo("Done", f"Extracted {len(emails)} emails. Failed: {len(failed)}")
    def copy_emails(self):
        emails = self.result_text.get("1.0", END).strip()
        if emails:
            self.clipboard_clear()
            self.clipboard_append(emails)
    def save_emails_txt(self):
        if not self.success: return
        file = filedialog.asksaveasfilename(defaultextension=".txt")
        if file:
            with open(file, "w", encoding="utf-8") as f:
                for e in self.success:
                    f.write(f"{e}\n")
    def save_emails_csv(self):
        if not self.success: return
        file = filedialog.asksaveasfilename(defaultextension=".csv")
        if file:
            pd.DataFrame({"email": self.success}).to_csv(file, index=False)
    def save_failed_txt(self):
        if not self.failed: return
        file = filedialog.asksaveasfilename(defaultextension=".txt")
        if file:
            with open(file, "w", encoding="utf-8") as f:
                for u in self.failed:
                    f.write(f"{u}\n")
    def save_failed_csv(self):
        if not self.failed: return
        file = filedialog.asksaveasfilename(defaultextension=".csv")
        if file:
            pd.DataFrame({"failed_url": self.failed}).to_csv(file, index=False)

# ========== MAIN APP ==========
class KRKZillowExtractor(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("K R K ENTERPRISES (BPO DATA PROCESSORS) ZILLOW URLS & EMAILS EXTRACTOR")
        self.geometry("1480x720")
        self.minsize(1100, 650)
        self.bg = NeuralNetworkBackground(self, width=1480, height=720, num_nodes=70)
        self.content = tk.Frame(self, bg="#ffffff", highlightthickness=0)
        self.content.place(relx=0.02, rely=0.02, relwidth=0.96, relheight=0.96)
        if os.path.exists(ICON_PATH):
            try:
                img = Image.open(ICON_PATH).resize((72, 72))
                self.logo_img = ImageTk.PhotoImage(img)
                tk.Label(self.content, image=self.logo_img, bg="#ffffff").pack(pady=(10, 0))
            except Exception:
                pass
        tk.Label(
            self.content,
            text="K R K ENTERPRISES (BPO DATA PROCESSORS)\nZILLOW URLS & EMAILS EXTRACTOR",
            font=("Segoe UI", 20, "bold"), fg="#0066cc", bg="#ffffff"
        ).pack(pady=10)
        style = ttk.Style(self)
        style.theme_use("clam")
        style.configure("TProgressbar", troughcolor="#ffffff", background="#5dade2")
        panels = tk.Frame(self.content, bg="#ffffff")
        panels.pack(fill="both", expand=True, padx=12, pady=10)
        self.panel1 = UrlExtractorPanel(panels)
        self.panel1.pack(side="left", fill="both", expand=True, padx=8, pady=8)
        self.panel2 = EmailExtractorPanel(panels)
        self.panel2.pack(side="left", fill="both", expand=True, padx=8, pady=8)
        self.panel1.set_url_consumer(self.panel2.load_urls)

if __name__ == "__main__":
    app = KRKZillowExtractor()
    app.mainloop()