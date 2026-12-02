from contextlib import redirect_stderr, redirect_stdout
import datetime
import io
import os
from pathlib import Path
import sys

from agents import _generate_with_resilience, get_available_models
from claude_provider import run_claude_video_analysis
from dotenv import dotenv_values, load_dotenv, set_key
from google import genai
from google.genai import types
from media_ingestor import prepare_proxy_chunks, upload_to_gemini
from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtGui import QFont, QTextCursor
from PyQt6.QtWidgets import (
    QApplication,
    QButtonGroup,
    QComboBox,
    QFileDialog,
    QFrame,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QPlainTextEdit,
    QProgressBar,
    QPushButton,
    QRadioButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)


# .exe olarak paketlendiğinde çalışılan ana klasörü sabitler
if getattr(sys, "frozen", False):
  APP_DIR = Path(sys.executable).resolve().parent
else:
  APP_DIR = Path(__file__).resolve().parent

os.chdir(APP_DIR)
# .exe yanına konulan ffmpeg.exe, ffprobe.exe ve yt-dlp.exe dosyalarını PATH'e ekler
os.environ["PATH"] = str(APP_DIR) + os.pathsep + os.environ.get("PATH", "")

load_dotenv()

ANIME_EDITING_PROMPT = (
    "Sen üst düzey bir YouTube video kurgucusu, görsel hikaye anlatıcısı ve"
    " kurgu otomasyonu mimarısın. \nSana verilen anime yorum/inceleme"
    " videosunu başından sonuna kadar hem görsel hem işitsel olarak analiz"
    " et. Amacın başlık veya açıklama yazmak değil; bu videonun **kurgu stilini"
    " (Editing DNA) tersine mühendislikle çözmek**, ileride kurguyu otomatize"
    " edebilmek için **kural tabanlı bir şablon çıkarmak** ve kurguyu bir üst"
    " seviyeye taşıyacak **gelişim raporu** hazırlamaktır.\n\nAnalizini aşağıdaki"
    " 6 ana başlık altında oluştur. ÖNEMLİ KURAL: Videonun sol üst köşesinde o"
    " anın gerçek zaman sayacı (`SS:DD:SS`) yazılıdır; tüm zaman damgalarını"
    " tahmin etmeden doğrudan sol üst köşedeki bu sayaçtan okuyarak (`DD:SS`"
    " formatında) kanıtla:\n\n### 1. Ritim, Tempo ve Kesme (Cut) Analizi\n-"
    " **Ortalama Sahne Süresi (ASL):** Videoda görüntünün ortalama kaç"
    " saniyede bir değiştiğini (hızlı kurgu mu, uzun bloklar mı)"
    " değerlendir.\n- **Kesme Türleri:** Sert kesmeler (Hard Cut), nefes"
    " boşluklarının alınması (Jump Cut), sesin görüntüden önce/sonra geldiği"
    " geçişler (J-Cut / L-Cut) nerelerde ve nasıl kullanılmış?\n- **Tempo"
    " Değişimleri:** Giriş (ilk 30 saniye), ana argüman bölümleri, mizahi"
    " anlar ve kapanış arasında kurgu hızı nasıl değişiyor? Zaman damgalarıyla"
    " 3-4 somut örnek ver.\n\n### 2. Görsel Katmanlar ve B-Roll Kullanım"
    " Stratejisi\n- **Ekran Paylaşımı Oranı:** Konuşmacı (yüz kamerası /"
    " PNGTuber / avatar) ile anime klipleri, manga panelleri ve tam ekran"
    " görseller arasındaki geçiş dengesi nasıl?\n- **Dinamik Hareketler"
    " (Keyframing):** Statik görsellerde veya konuşmacı kamerasında ani"
    " yakınlaştırma (Punch-in Zoom), yavaş yaklaşma (Ken Burns), ekran"
    " sallanması veya kaydırma hareketleri hangi duygu durumlarında"
    " tetikleniyor?\n- **Metin, Meme ve Grafik Bindirmeleri (Overlays):**"
    " Ekrana gelen yazılar, karakter isim kartları, yeşil ekran/meme kesitleri"
    " veya sansür/vurgular ne sıklıkta ve hangi amaçla (bilgi verme, komedi,"
    " vurgu) kullanılmış?\n\n### 3. Ses Tasarımı, Müzik ve Atmosfer"
    " Yönetimi\n- **Arka Plan Müziği (BGM):** Müzik seçimi (anime OST, lo-fi,"
    " gerilim vb.) anlatımın tonuna göre nerelerde değişiyor veya tamamen"
    " kesiliyor? (Sessizliğin mizah veya ciddiyet için kullanıldığı anları"
    " `DD:SS` ile işaretle.)\n- **Ses Efektleri (SFX):** Geçişlerdeki"
    " *whoosh*, vurgu anlarındaki *pop/boom*, komedi anlarındaki anime efekt"
    " sesleri nasıl konumlandırılmış?\n- **Ses Miksajı:** Konuşmacı sesi ile"
    " anime sahne sesleri/müzik arasındaki denge (ducking) nasıl"
    " yönetilmiş?\n\n### 4. Kurgu Otomasyonu İçin"
    ' "Tetikleyici -> Aksiyon" Kuralları (En Kritik Bölüm)\n'
    "Bu kanalın kurgusunu gelecekte yapay zeka veya script ile otomatize"
    " edebilmek için videodan çıkardığın **tekrarlanabilir kurgu kalıplarını**"
    " `EĞER [Konuşma/Sahne Tetikleyicisi] OLURSA -> [Kurgu Aksiyonu] UYGULA`"
    " formatında listele. (En az 8-10 somut kural çıkar; örneğin: *\"EĞER"
    " konuşmacı bir anime karakterinin adını ilk kez anarsa -> 2 saniyeliğine"
    " karakterin manga panelini veya tanıtım sahnesini %105 zoom ile ekrana"
    ' getir"* gibi.)\n\n### 5. Kurgusal Güçlü Yönler ve Gelişim / İyileştirme'
    " Önerileri\n- **İzleyiciyi Tutan (Retention) Doğru Hamleler:** Videonun"
    " temposunu kurtaran ve izleyiciyi ekranda tutan en başarılı 3 kurgu"
    " dokunuşu (zaman damgalarıyla).\n- **Sıkıcılaşan / Düşen Noktalar:**"
    " Görsel değişimin geciktiği, tekrara düşen veya kurgu müdahalesiyle çok"
    " daha vurucu hale gelebilecek anlar (`DD:SS` belirterek) ve bunların nasıl"
    " düzeltileceği.\n\n### 6. Kanalın"
    ' "Kurgu Stili DNA Profili" (Sistem Şablonu)\n'
    "Raporun en sonunda, bu kanalın diğer videolarını da aynı stille"
    " kurgulamak veya yeni videoları bu standartla kıyaslamak için"
    ' kullanılabilecek özet bir **"Kurgu Stil Rehberi (Style Blueprint)"**'
    " oluştur (Tempo puanı, kesme sıklığı, görsel yoğunluk, imza geçişler ve"
    " kurgu kuralları özeti)."
)

GAMING_SEO_PROMPT = (
    "Sen Türkçe YouTube oyun kanalı için çalışan uzman bir içerik ve SEO"
    " stratejistisin.\nSana verilen oynanış videosunu (hem görsel sahneleri"
    " hem Türkçe sesli yorumları) baştan sona analiz et.\nVideonun sol üst"
    " köşesindeki gerçek zaman sayacını (`SS:DD:SS`) okuyarak doğru zaman"
    " damgalarını çıkar.\n\nÇıktıyı aşağıdaki başlıklarla eksiksiz"
    " oluştur:\n\n### 1. 5 Farklı Başlık Örneği\n- Hikaye/Seçim Odaklı\n-"
    " Aksiyon/Savaş Odaklı\n- Merak Uyandıran (Clickbait olmayan)\n- Klasik"
    " Walkthrough SEO Odaklı\n- Kısa & Vurucu Başlık\n\n### 2. 5 Farklı"
    " Açıklama Örneği (Zaman Damgaları Dahil)\nHer birinin altına sol üst"
    " sayaçtan okuduğun kesin zaman damgalarını (`00:00 - ...`) ekle.\n\n###"
    " 3. Yazılabilecek Tüm Etiketler\nHem YouTube Studio 500 karakter sınırına"
    " uygun virgüllü bloğu hem de tüm Türkçe/İngilizce geniş etiket havuzunu"
    " listele."
)

PROVIDERS = {
    "gemini": {
        "label": "Google Gemini (Aktif)",
        "env_key": "GEMINI_API_KEY",
        "placeholder": "AQ.Ab8RN6... veya AIzaSy...",
        "active": True,
        "status_msg": (
            "Durum: Aktif. Doğrudan video + ses akışı üzerinden analiz yapar."
        ),
    },
    "claude": {
        "label": "Anthropic Claude / Claude Code (Aktif)",
        "env_key": "ANTHROPIC_API_KEY",
        "placeholder": "sk-ant-api... veya sk-ant-oat... ya da 'CLI'",
        "active": True,
        "status_msg": (
            "Durum: Aktif. Claude Code CLI (sk-ant-oat... / CLI) veya"
            " Anthropic API (sk-ant-api...) desteklenir."
        ),
    },
    "openai": {
        "label": "OpenAI GPT (Yakında)",
        "env_key": "OPENAI_API_KEY",
        "placeholder": "sk-proj-...",
        "active": False,
        "status_msg": (
            "Durum: Sonraki aşamada aktif edilecek. API anahtarınızı şimdiden"
            " kaydedebilirsiniz."
        ),
    },
}


class StreamRedirector(io.TextIOBase):
  """Arka plan iş parçacığındaki print çıktılarının gömülü konsola akmasını sağlar."""

  def __init__(self, log_signal):
    super().__init__()
    self.log_signal = log_signal

  def write(self, text):
    if text:
      for line in text.splitlines():
        if line.strip():
          self.log_signal.emit(line)
    return len(text)

  def flush(self):
    pass


class AnalysisWorker(QThread):
  log_signal = pyqtSignal(str)
  finished_signal = pyqtSignal(bool, str)

  def __init__(
      self,
      provider_key: str,
      api_key: str,
      media_source: str,
      prompt_text: str,
      report_name: str,
  ):
    super().__init__()
    self.provider_key = provider_key
    self.api_key = api_key.strip()
    self.media_source = media_source.strip()
    self.prompt_text = prompt_text.strip()
    self.report_name = report_name.strip() or "analiz_raporu"

  def run(self):
    redirector = StreamRedirector(self.log_signal)
    with redirect_stdout(redirector), redirect_stderr(redirector):
      try:
        if self.provider_key == "openai":
          print(
              "[Bilgi] OpenAI GPT modülü sonraki sürümde aktif edilecek. API"
              " anahtarınız hazır tutuldu."
          )
          self.finished_signal.emit(
              False,
              "GPT entegrasyonu henüz aktif değil; Gemini veya Claude ile"
              " analiz yapabilirsiniz.",
          )
          return

        if self.provider_key == "claude":
          final_report = run_claude_video_analysis(
              token=self.api_key,
              media_source=self.media_source,
              prompt_text=self.prompt_text,
          )
        else:
          # Gemini Çalışma Akışı
          os.environ["GEMINI_API_KEY"] = self.api_key
          client = genai.Client(
              api_key=self.api_key,
              http_options=types.HttpOptions(api_version="v1beta"),
          )

          models = get_available_models(client)
          print(f"[Sistem] Aktif model sırası: {', '.join(models[:3])}")

          chunks = prepare_proxy_chunks(self.media_source, chunk_seconds=2700)
          part_reports = []

          for idx, (chunk_path, offset_sec) in enumerate(chunks, 1):
            uploaded_file = None
            try:
              uploaded_file = upload_to_gemini(client, chunk_path)
              part_note = (
                  f"\n\n[Not: Bu video parça {idx}/{len(chunks)}. Zaman"
                  f" damgalarını videonun {offset_sec // 60}. dakikasından"
                  " itibaren hesaplayarak yaz.]"
                  if len(chunks) > 1
                  else ""
              )
              print(
                  f"[Analiz] Parça {idx}/{len(chunks)} prompt talimatlarına göre"
                  " inceleniyor..."
              )

              response = _generate_with_resilience(
                  client=client,
                  models=models,
                  contents=[uploaded_file, self.prompt_text + part_note],
                  config=types.GenerateContentConfig(temperature=0.3),
              )
              part_reports.append(response.text)
            finally:
              if uploaded_file:
                client.files.delete(name=uploaded_file.name)
                print("[Temizlik] Geçici bulut dosyası silindi.")

          final_report = "\n\n---\n\n".join(part_reports)

        safe_name = "".join(
            c if c.isalnum() or c in ("-", "_") else "_"
            for c in self.report_name
        ).strip("_")
        out_file = Path(f"rapor_{self.provider_key}_{safe_name}.md")
        out_file.write_text(final_report, encoding="utf-8")

        full_path = str(out_file.resolve())
        print(f"[Başarılı] Rapor oluşturuldu: {full_path}")
        self.finished_signal.emit(True, full_path)

      except Exception as exc:
        print(f"[Hata] İşlem durduruldu: {exc}")
        self.finished_signal.emit(False, str(exc))


class VideoAgentMainWindow(QMainWindow):

  def __init__(self):
    super().__init__()
    self.setWindowTitle("Multi-AI Video & Kurgu Analiz Stüdyosu")
    self.resize(1320, 820)
    self.worker = None
    self.last_output_path = None
    self.env_path = Path(".env")
    self.env_path.touch(exist_ok=True)

    self._apply_dark_theme()
    self._build_ui()
    self._on_provider_changed(0)

  def _apply_dark_theme(self):
    self.setStyleSheet("""
            QMainWindow, QWidget {
                background-color: #16181d;
                color: #e4e7ec;
                font-family: 'Segoe UI', sans-serif;
                font-size: 13px;
            }
            QGroupBox {
                border: 1px solid #2c313c;
                border-radius: 8px;
                margin-top: 12px;
                padding: 12px 10px 10px 10px;
                font-weight: bold;
                color: #98a2b3;
            }
            QGroupBox::title {
                subcontrol-origin: margin;
                left: 12px;
                padding: 0 6px;
            }
            QLineEdit, QComboBox, QPlainTextEdit {
                background-color: #1f232b;
                border: 1px solid #343a46;
                border-radius: 6px;
                padding: 7px 10px;
                color: #f2f4f7;
                selection-background-color: #3b82f6;
            }
            QLineEdit:focus, QComboBox:focus, QPlainTextEdit:focus {
                border: 1px solid #3b82f6;
            }
            QLineEdit:disabled {
                background-color: #181b21;
                color: #667085;
            }
            QPushButton {
                background-color: #262b35;
                border: 1px solid #383f4d;
                border-radius: 6px;
                padding: 7px 14px;
                color: #e4e7ec;
                font-weight: 600;
            }
            QPushButton:hover {
                background-color: #313846;
            }
            QPushButton:disabled {
                background-color: #1c1f26;
                color: #667085;
            }
            QPushButton#PrimaryBtn {
                background-color: #2563eb;
                border: 1px solid #3b82f6;
                color: #ffffff;
                font-size: 14px;
                padding: 11px;
            }
            QPushButton#PrimaryBtn:hover {
                background-color: #1d4ed8;
            }
            QPushButton#PrimaryBtn:disabled {
                background-color: #1e3a8a;
                color: #93c5fd;
            }
            QProgressBar {
                border: 1px solid #2c313c;
                border-radius: 5px;
                background-color: #1f232b;
                height: 10px;
                text-align: center;
            }
            QProgressBar::chunk {
                background-color: #3b82f6;
                border-radius: 4px;
            }
            """)

  def _build_ui(self):
    central = QWidget()
    self.setCentralWidget(central)
    root_layout = QHBoxLayout(central)
    root_layout.setContentsMargins(14, 14, 14, 14)
    root_layout.setSpacing(14)

    # ================= SOL PANEL =================
    left_panel = QFrame()
    left_panel.setFixedWidth(410)
    left_layout = QVBoxLayout(left_panel)
    left_layout.setContentsMargins(0, 0, 0, 0)
    left_layout.setSpacing(12)

    # 1. AI Seçimi (En Üst)
    ai_group = QGroupBox("1. Yapay Zeka Sağlayıcısı Seçimi")
    ai_layout = QVBoxLayout(ai_group)

    self.provider_combo = QComboBox()
    for key, info in PROVIDERS.items():
      self.provider_combo.addItem(info["label"], userData=key)
    self.provider_combo.currentIndexChanged.connect(self._on_provider_changed)

    self.provider_status_lbl = QLabel()
    self.provider_status_lbl.setWordWrap(True)

    ai_layout.addWidget(self.provider_combo)
    ai_layout.addWidget(self.provider_status_lbl)
    left_layout.addWidget(ai_group)

    # 2. API Token Alanı (AI Seçiminin Hemen Altı)
    token_group = QGroupBox("2. API Anahtarı / OAuth Token")
    token_layout = QVBoxLayout(token_group)

    self.token_key_lbl = QLabel("GEMINI_API_KEY:")
    self.token_key_lbl.setStyleSheet("font-weight: normal; color: #cbd5e1;")

    token_row = QHBoxLayout()
    self.token_input = QLineEdit()
    self.token_input.setEchoMode(QLineEdit.EchoMode.Password)

    self.toggle_token_btn = QPushButton("Göster")
    self.toggle_token_btn.setFixedWidth(68)
    self.toggle_token_btn.clicked.connect(self._toggle_token_visibility)

    token_row.addWidget(self.token_input)
    token_row.addWidget(self.toggle_token_btn)

    self.save_token_btn = QPushButton("Anahtarı .env Dosyasına Kaydet")
    self.save_token_btn.clicked.connect(self._save_current_token)

    token_layout.addWidget(self.token_key_lbl)
    token_layout.addLayout(token_row)
    token_layout.addWidget(self.save_token_btn)
    left_layout.addWidget(token_group)

    # 3. Video Kaynağı (YouTube Linki veya PC Dosyası)
    media_group = QGroupBox("3. Video Kaynağı")
    media_layout = QVBoxLayout(media_group)

    mode_row = QHBoxLayout()
    self.radio_youtube = QRadioButton("YouTube Linki")
    self.radio_local = QRadioButton("Bilgisayardan Dosya Seç")
    self.radio_youtube.setChecked(True)

    self.source_mode_group = QButtonGroup(self)
    self.source_mode_group.addButton(self.radio_youtube)
    self.source_mode_group.addButton(self.radio_local)
    self.radio_youtube.toggled.connect(self._on_source_mode_changed)

    mode_row.addWidget(self.radio_youtube)
    mode_row.addWidget(self.radio_local)
    media_layout.addLayout(mode_row)

    self.youtube_input = QLineEdit()
    self.youtube_input.setPlaceholderText(
        "https://www.youtube.com/watch?v=..."
    )
    media_layout.addWidget(self.youtube_input)

    file_row = QHBoxLayout()
    self.local_file_input = QLineEdit()
    self.local_file_input.setPlaceholderText(
        "C:\\Videolar\\kayit.mp4 veya .mkv"
    )
    self.local_file_input.setEnabled(False)

    self.browse_file_btn = QPushButton("Dosya Seç...")
    self.browse_file_btn.setEnabled(False)
    self.browse_file_btn.clicked.connect(self._browse_local_video)

    file_row.addWidget(self.local_file_input)
    file_row.addWidget(self.browse_file_btn)
    media_layout.addLayout(file_row)

    name_lbl = QLabel("Oluşturulacak Rapor Adı:")
    name_lbl.setStyleSheet(
        "font-weight: normal; color: #cbd5e1; margin-top: 6px;"
    )
    self.report_name_input = QLineEdit("anime_kurgu_raporu")
    media_layout.addWidget(name_lbl)
    media_layout.addWidget(self.report_name_input)

    left_layout.addWidget(media_group)

    # Çalıştırma ve Çıktı Butonları
    self.run_btn = QPushButton("▶ Analizi Başlat")
    self.run_btn.setObjectName("PrimaryBtn")
    self.run_btn.clicked.connect(self._start_analysis)
    left_layout.addWidget(self.run_btn)

    self.open_output_btn = QPushButton("Son Oluşturulan Raporu Aç")
    self.open_output_btn.setEnabled(False)
    self.open_output_btn.clicked.connect(self._open_last_report)
    left_layout.addWidget(self.open_output_btn)

    left_layout.addStretch()
    root_layout.addWidget(left_panel)

    # ================= SAĞ PANEL =================
    right_splitter = QSplitter(Qt.Orientation.Vertical)

    prompt_group = QGroupBox(
        "4. Sistem & Analiz Promptu (Düzenlenebilir / Kaydırılabilir)"
    )
    prompt_layout = QVBoxLayout(prompt_group)

    preset_bar = QHBoxLayout()
    preset_lbl = QLabel("Hazır Şablon:")
    preset_lbl.setStyleSheet("font-weight: normal; color: #cbd5e1;")

    self.preset_combo = QComboBox()
    self.preset_combo.addItem(
        "Anime Kurgu Stili & Otomasyon Raporu",
        userData=ANIME_EDITING_PROMPT,
    )
    self.preset_combo.addItem(
        "Oyun Videosu Başlık / Açıklama / Etiket",
        userData=GAMING_SEO_PROMPT,
    )
    self.preset_combo.addItem("Boş Şablon (Sıfırdan Yaz)", userData="")
    self.preset_combo.currentIndexChanged.connect(self._on_preset_changed)

    reset_prompt_btn = QPushButton("Şablonu Geri Yükle")
    reset_prompt_btn.clicked.connect(
        lambda: self._on_preset_changed(self.preset_combo.currentIndex())
    )

    preset_bar.addWidget(preset_lbl)
    preset_bar.addWidget(self.preset_combo, stretch=1)
    preset_bar.addWidget(reset_prompt_btn)
    prompt_layout.addLayout(preset_bar)

    self.prompt_editor = QPlainTextEdit()
    self.prompt_editor.setFont(QFont("Consolas", 11))
    self.prompt_editor.setVerticalScrollBarPolicy(
        Qt.ScrollBarPolicy.ScrollBarAlwaysOn
    )
    self.prompt_editor.setPlainText(ANIME_EDITING_PROMPT)
    prompt_layout.addWidget(self.prompt_editor)

    right_splitter.addWidget(prompt_group)

    console_group = QGroupBox("5. Canlı İşlem Konsolu ve Durum")
    console_layout = QVBoxLayout(console_group)

    self.progress_bar = QProgressBar()
    self.progress_bar.setValue(0)
    self.progress_bar.setTextVisible(False)
    console_layout.addWidget(self.progress_bar)

    self.console_output = QPlainTextEdit()
    self.console_output.setReadOnly(True)
    self.console_output.setFont(QFont("Consolas", 10))
    self.console_output.setStyleSheet(
        "background-color: #0f1115; color: #4ade80; border: 1px solid #262b35;"
    )
    self.console_output.setVerticalScrollBarPolicy(
        Qt.ScrollBarPolicy.ScrollBarAlwaysOn
    )
    console_layout.addWidget(self.console_output)

    clear_log_btn = QPushButton("Konsolu Temizle")
    clear_log_btn.setFixedWidth(130)
    clear_log_btn.clicked.connect(self.console_output.clear)
    console_layout.addWidget(
        clear_log_btn, alignment=Qt.AlignmentFlag.AlignRight
    )

    right_splitter.addWidget(console_group)
    right_splitter.setSizes([540, 240])

    root_layout.addWidget(right_splitter, stretch=1)
    self._log("Uygulama hazır. AI sağlayıcısını ve video kaynağını seçin.")

  def _log(self, message: str):
    now = datetime.datetime.now().strftime("%H:%M:%S")
    self.console_output.appendPlainText(f"[{now}] {message}")
    cursor = self.console_output.textCursor()
    cursor.movePosition(QTextCursor.MoveOperation.End)
    self.console_output.setTextCursor(cursor)

  def _on_provider_changed(self, index: int):
    key = self.provider_combo.itemData(index)
    info = PROVIDERS[key]
    env_name = info["env_key"]

    self.token_key_lbl.setText(f"{env_name}:")
    self.token_input.setPlaceholderText(info["placeholder"])

    env_vals = dotenv_values(self.env_path)
    saved_val = env_vals.get(env_name) or os.environ.get(env_name, "")
    self.token_input.setText(saved_val)

    self.provider_status_lbl.setText(info["status_msg"])
    if info["active"]:
      self.provider_status_lbl.setStyleSheet(
          "color: #4ade80; font-weight: normal; font-size: 12px;"
      )
    else:
      self.provider_status_lbl.setStyleSheet(
          "color: #fbbf24; font-weight: normal; font-size: 12px;"
      )

  def _toggle_token_visibility(self):
    if self.token_input.echoMode() == QLineEdit.EchoMode.Password:
      self.token_input.setEchoMode(QLineEdit.EchoMode.Normal)
      self.toggle_token_btn.setText("Gizle")
    else:
      self.token_input.setEchoMode(QLineEdit.EchoMode.Password)
      self.toggle_token_btn.setText("Göster")

  def _save_current_token(self):
    key = self.provider_combo.currentData()
    env_name = PROVIDERS[key]["env_key"]
    val = self.token_input.text().strip()
    if not val:
      self._log(f"[Uyarı] {env_name} alanı boş olduğu için kaydedilmedi.")
      return
    set_key(str(self.env_path), env_name, val)
    os.environ[env_name] = val
    self._log(f"[Kayıt] {env_name} başarıyla .env dosyasına kaydedildi.")

  def _on_source_mode_changed(self):
    use_yt = self.radio_youtube.isChecked()
    self.youtube_input.setEnabled(use_yt)
    self.local_file_input.setEnabled(not use_yt)
    self.browse_file_btn.setEnabled(not use_yt)

  def _browse_local_video(self):
    file_path, _ = QFileDialog.getOpenFileName(
        self,
        "Video Dosyası Seç",
        "",
        "Video Dosyaları (*.mp4 *.mkv *.mov *.avi *.webm);;Tüm Dosyalar (*.*)",
    )
    if file_path:
      self.local_file_input.setText(file_path)
      self._log(f"[Dosya] Seçilen video: {file_path}")

  def _on_preset_changed(self, index: int):
    template_text = self.preset_combo.itemData(index)
    self.prompt_editor.setPlainText(template_text or "")

  def _start_analysis(self):
    provider_key = self.provider_combo.currentData()
    api_key = self.token_input.text().strip()
    prompt_text = self.prompt_editor.toPlainText().strip()
    report_name = self.report_name_input.text().strip()

    if not api_key and provider_key != "claude":
      self._log(
          "[Hata] Lütfen seçili AI sağlayıcısı için API anahtarını girin."
      )
      return

    if not api_key and provider_key == "claude":
      api_key = "CLI"
      self._log(
          "[Bilgi] Token alanı boş bırakıldı; yerel Claude Code CLI oturumu"
          " denenecek."
      )

    if self.radio_youtube.isChecked():
      source = self.youtube_input.text().strip()
      if not source.startswith(("http://", "https://")):
        self._log("[Hata] Lütfen geçerli bir YouTube video linki girin.")
        return
    else:
      source = self.local_file_input.text().strip()
      if not source or not Path(source).exists():
        self._log(
            "[Hata] Lütfen bilgisayardan geçerli bir video dosyası seçin."
        )
        return

    if not prompt_text:
      self._log("[Hata] Prompt alanı boş bırakılamaz.")
      return

    self.run_btn.setEnabled(False)
    self.open_output_btn.setEnabled(False)
    self.progress_bar.setRange(0, 0)
    self._log("==========================================")
    self._log(f"İşlem başlatıldı -> Sağlayıcı: {provider_key.upper()}")

    self.worker = AnalysisWorker(
        provider_key=provider_key,
        api_key=api_key,
        media_source=source,
        prompt_text=prompt_text,
        report_name=report_name,
    )
    self.worker.log_signal.connect(self._log)
    self.worker.finished_signal.connect(self._on_analysis_finished)
    self.worker.start()

  def _on_analysis_finished(self, success: bool, info: str):
    self.run_btn.setEnabled(True)
    self.progress_bar.setRange(0, 100)

    if success:
      self.progress_bar.setValue(100)
      self.last_output_path = info
      self.open_output_btn.setEnabled(True)
      self._log(
          "Tamamlandı! Sağ alttaki 'Son Oluşturulan Raporu Aç' butonuyla"
          " dosyayı açabilirsiniz."
      )
    else:
      self.progress_bar.setValue(0)
      self._log(f"İşlem tamamlanamadı: {info}")

  def _open_last_report(self):
    if self.last_output_path and Path(self.last_output_path).exists():
      os.startfile(self.last_output_path)


if __name__ == "__main__":
  app = QApplication(sys.argv)
  window = VideoAgentMainWindow()
  window.show()
  sys.exit(app.exec())