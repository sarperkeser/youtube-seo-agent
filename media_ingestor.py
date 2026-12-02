import hashlib
from pathlib import Path
import re
import subprocess
import time
from google import genai

CACHE_DIR = Path("./proxy_cache")
CACHE_DIR.mkdir(exist_ok=True)


def _get_cache_path(identifier: str) -> Path:
  digest = hashlib.md5(identifier.encode("utf-8")).hexdigest()[:12]
  return CACHE_DIR / f"proxy_{digest}.mp4"


def _get_video_duration_seconds(video_path: Path) -> float:
  """Videonun toplam süresini saniye cinsinden ölçer."""
  try:
    res = subprocess.run(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            str(video_path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    return float(res.stdout.strip())
  except Exception:
    # ffprobe başarısız olursa ffmpeg çıktısından süreyi okur
    res = subprocess.run(
        ["ffmpeg", "-i", str(video_path)], capture_output=True, text=True
    )
    match = re.search(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)", res.stderr)
    if match:
      h, m, s = map(float, match.groups())
      return h * 3600 + m * 60 + s
    return 0.0


# def _transcode_to_proxy(input_video: Path, output_proxy: Path) -> Path:
#   """Ham videoyu 480p, 1 FPS ve düşük bit hızlı proxy formatına sıkıştırır."""
#   vf_filter = "fps=3,scale=854:-2"

#   # -b:v 0 ve -maxrate 300k NVENC'in dosyayı gereksiz şişirmesini önler
#   nvenc_cmd = [
#       "ffmpeg",
#       "-y",
#       "-i",
#       str(input_video),
#       "-vf",
#       vf_filter,
#       "-c:v",
#       "h264_nvenc",
#       "-rc",
#       "vbr",
#       "-cq",
#       "34",
#       "-b:v",
#       "0",
#       "-maxrate",
#       "300k",
#       "-bufsize",
#       "600k",
#       "-c:a",
#       "aac",
#       "-b:a",
#       "64k",
#       "-ac",
#       "1",
#       str(output_proxy),
#   ]
#   cpu_cmd = [
#       "ffmpeg",
#       "-y",
#       "-i",
#       str(input_video),
#       "-vf",
#       vf_filter,
#       "-c:v",
#       "libx264",
#       "-preset",
#       "ultrafast",
#       "-crf",
#       "32",
#       "-maxrate",
#       "300k",
#       "-bufsize",
#       "600k",
#       "-c:a",
#       "aac",
#       "-b:a",
#       "64k",
#       "-ac",
#       "1",
#       str(output_proxy),
#   ]

#   try:
#     subprocess.run(
#         nvenc_cmd,
#         check=True,
#         stdout=subprocess.DEVNULL,
#         stderr=subprocess.DEVNULL,
#     )
#   except subprocess.CalledProcessError:
#     subprocess.run(
#         cpu_cmd,
#         check=True,
#         stdout=subprocess.DEVNULL,
#         stderr=subprocess.DEVNULL,
#     )

#   return output_proxy


def _transcode_to_proxy(input_video: Path, output_proxy: Path) -> Path:
  """Ham videoyu 480p, 2 FPS ve sol üst köşesine gerçek zaman sayacı basılmış proxy formatına dönüştürür."""
  # Sol üst köşeye siyah kutu içinde beyaz fontla gerçek zamanı (SS:DD:SS) basar
  drawtext = (
      "drawtext=fontfile='C\\:/Windows/Fonts/consola.ttf':"
      "text='%{pts\\:hms}':"
      "x=12:y=12:fontsize=24:fontcolor=white:"
      "box=1:boxcolor=black@0.85:boxborderw=6"
  )
  vf_with_timer = f"scale=854:-2,{drawtext},fps=3"
  vf_fallback = "scale=854:-2,fps=3"

  commands = [
      # 1. NVENC + Zaman Sayacı
      [
          "ffmpeg",
          "-y",
          "-i",
          str(input_video),
          "-vf",
          vf_with_timer,
          "-c:v",
          "h264_nvenc",
          "-rc",
          "vbr",
          "-cq",
          "34",
          "-b:v",
          "0",
          "-maxrate",
          "350k",
          "-bufsize",
          "700k",
          "-c:a",
          "aac",
          "-b:a",
          "64k",
          "-ac",
          "1",
          str(output_proxy),
      ],
      # 2. CPU (libx264) + Zaman Sayacı
      [
          "ffmpeg",
          "-y",
          "-i",
          str(input_video),
          "-vf",
          vf_with_timer,
          "-c:v",
          "libx264",
          "-preset",
          "ultrafast",
          "-crf",
          "32",
          "-maxrate",
          "350k",
          "-bufsize",
          "700k",
          "-c:a",
          "aac",
          "-b:a",
          "64k",
          "-ac",
          "1",
          str(output_proxy),
      ],
      # 3. Font bulunamazsa sayaçsız CPU fallback
      [
          "ffmpeg",
          "-y",
          "-i",
          str(input_video),
          "-vf",
          vf_fallback,
          "-c:v",
          "libx264",
          "-preset",
          "ultrafast",
          "-crf",
          "32",
          "-maxrate",
          "350k",
          "-bufsize",
          "700k",
          "-c:a",
          "aac",
          "-b:a",
          "64k",
          "-ac",
          "1",
          str(output_proxy),
      ],
  ]

  for cmd in commands:
    try:
      subprocess.run(
          cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
      )
      return output_proxy
    except subprocess.CalledProcessError:
      continue

  raise RuntimeError("FFmpeg video sıkıştırma işlemi başarısız oldu.")


def _download_private_youtube(
    url: str, raw_target: Path, cookies_file: str = "cookies.txt"
) -> Path:
  """Gizli, liste dışı veya yaş kısıtlamalı YouTube videosunu yt-dlp ile çeker."""
  cmd = [
      "yt-dlp",
      "-f",
      "bestvideo[height<=480]+bestaudio/best[height<=480]/bestvideo+bestaudio/best",
      "--extractor-args",
      "youtube:player_client=default,web_safari",
      "--merge-output-format",
      "mp4",
      "-o",
      str(raw_target),
  ]

  if Path(cookies_file).exists():
    cmd.extend(["--cookies", cookies_file])
  else:
    cmd.extend(["--cookies-from-browser", "firefox"])

  cmd.append(url)
  subprocess.run(cmd, check=True)
  return raw_target


def prepare_proxy_chunks(
    source: str, chunk_seconds: int = 2700
) -> list[tuple[Path, int]]:
  """
    Videoyu hazırlar ve 45 dakikadan (2700 sn) uzunsa token limitine takılmaması için
    yeniden kodlama yapmadan (-c copy) parçalara ayırır.
    Dönüş: [(dosya_yolu, baslangic_saniyesi), ...]
    """
  is_url = source.startswith(("http://", "https://"))
  proxy_path = _get_cache_path(source)

  if not proxy_path.exists():
    if is_url:
      print(
          "[1/4 MediaIngestor] Gizli/kısıtlı YouTube videosu yt-dlp ile"
          " çekiliyor..."
      )
      temp_raw = proxy_path.with_name(f"raw_{proxy_path.name}")
      try:
        _download_private_youtube(source, temp_raw)
        print(
            "[1/4 MediaIngestor] İndirilen video 1 FPS proxy formatına"
            " dönüştürülüyor..."
        )
        _transcode_to_proxy(temp_raw, proxy_path)
      finally:
        if temp_raw.exists():
          temp_raw.unlink()
    else:
      local_file = Path(source)
      if not local_file.exists():
        raise FileNotFoundError(f"Yerel video bulunamadı: {source}")
      print(
          f"[1/4 MediaIngestor] Yerel video ({local_file.name}) sıkıştırılıyor..."
      )
      _transcode_to_proxy(local_file, proxy_path)
  else:
    print("[1/4 MediaIngestor] Önbellekteki proxy dosyası kullanılıyor.")

  duration = _get_video_duration_seconds(proxy_path)
  mins = int(duration // 60)
  print(
      f"[1/4 MediaIngestor] Toplam video süresi: ~{mins} dakika"
      f" ({proxy_path.stat().st_size / (1024*1024):.1f} MB)"
  )

  if duration <= chunk_seconds:
    return [(proxy_path, 0)]

  # 45 dakikadan uzun videoları -c copy ile saniyeler içinde böl
  chunk_dir = CACHE_DIR / f"chunks_{proxy_path.stem}"
  chunk_dir.mkdir(exist_ok=True)
  existing_chunks = sorted(chunk_dir.glob("part_*.mp4"))

  if not existing_chunks:
    print(
        "[1/4 MediaIngestor] Video 45 dakikalık analiz parçalarına"
        " ayrılıyor..."
    )
    pattern = str(chunk_dir / "part_%03d.mp4")
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(proxy_path),
            "-c",
            "copy",
            "-map",
            "0",
            "-segment_time",
            str(chunk_seconds),
            "-f",
            "segment",
            "-reset_timestamps",
            "1",
            pattern,
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    existing_chunks = sorted(chunk_dir.glob("part_*.mp4"))

  chunks_with_offsets = []
  current_offset = 0
  for chunk_file in existing_chunks:
    chunks_with_offsets.append((chunk_file, current_offset))
    chunk_dur = _get_video_duration_seconds(chunk_file)
    current_offset += int(round(chunk_dur))

  print(f"[1/4 MediaIngestor] Toplam {len(chunks_with_offsets)} parça hazır.")
  return chunks_with_offsets


def upload_to_gemini(client: genai.Client, file_path: Path):
  """Tek bir analiz dosyasını Gemini File API'ye yükler ve aktif olmasını bekler."""
  size_mb = file_path.stat().st_size / (1024 * 1024)
  print(f"   -> {file_path.name} ({size_mb:.1f} MB) Gemini'ye yükleniyor...")
  uploaded_file = client.files.upload(file=str(file_path))

  while uploaded_file.state.name == "PROCESSING":
    time.sleep(5)
    uploaded_file = client.files.get(name=uploaded_file.name)

  if uploaded_file.state.name != "ACTIVE":
    raise RuntimeError(
        f"Gemini dosya işleme hatası: {uploaded_file.state.name}"
    )

  return uploaded_file