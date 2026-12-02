import base64
import os
from pathlib import Path
import shutil
import subprocess
from media_ingestor import prepare_proxy_chunks

CLAUDE_MODELS = [
    "claude-sonnet-4-6",
    "claude-3-7-sonnet-latest",
    "claude-3-5-sonnet-latest",
]


def _format_mmss(seconds: int) -> str:
  m = seconds // 60
  s = seconds % 60
  return f"{m:02d}:{s:02d}"


def _extract_frames_and_transcript(
    proxy_path: Path, frame_interval_sec: int = 3
) -> tuple[Path, list[Path], str]:
  """
    Zaman sayacı basılı proxy videodan:
    1) Her N saniyede bir JPEG kare çıkarır (dosya adında da zaman damgası bulunur).
    2) Ses kanalını ayırıp faster-whisper kuruluysa [DD:SS] zaman damgalı döküm üretir.
    """
  work_dir = proxy_path.parent / f"claude_assets_{proxy_path.stem}"
  work_dir.mkdir(exist_ok=True)

  existing_frames = sorted(work_dir.glob("frame_*.jpg"))
  if not existing_frames:
    print(
        "[Claude Hazırlık] Videodan zaman damgalı kareler çıkarılıyor"
        f" (1 kare / {frame_interval_sec} sn)..."
    )
    raw_pattern = str(work_dir / "raw_%04d.jpg")
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            str(proxy_path),
            "-vf",
            f"fps=1/{frame_interval_sec},scale=768:-2",
            "-q:v",
            "5",
            raw_pattern,
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    raw_files = sorted(work_dir.glob("raw_*.jpg"))
    for idx, rf in enumerate(raw_files):
      sec = idx * frame_interval_sec
      mm = sec // 60
      ss = sec % 60
      named_path = work_dir / f"frame_{idx+1:04d}_{mm:02d}m{ss:02d}s.jpg"
      rf.rename(named_path)

    existing_frames = sorted(work_dir.glob("frame_*.jpg"))

  print(f"[Claude Hazırlık] Toplam {len(existing_frames)} görsel kare hazır.")

  # Ses dökümü (Transcript)
  transcript_file = work_dir / "transcript.txt"
  if transcript_file.exists():
    transcript_text = transcript_file.read_text(encoding="utf-8")
  else:
    transcript_text = ""
    audio_path = work_dir / "audio.mp3"
    if not audio_path.exists():
      subprocess.run(
          [
              "ffmpeg",
              "-y",
              "-i",
              str(proxy_path),
              "-vn",
              "-ac",
              "1",
              "-ar",
              "16000",
              "-b:a",
              "48k",
              str(audio_path),
          ],
          check=True,
          stdout=subprocess.DEVNULL,
          stderr=subprocess.DEVNULL,
      )

    try:
      from faster_whisper import WhisperModel

      print(
          "[Claude Hazırlık] Türkçe konuşma ve zaman damgaları çıkarılıyor"
          " (Whisper)..."
      )
      model = WhisperModel("base", device="auto", compute_type="int8")
      segments, _ = model.transcribe(str(audio_path), language="tr")
      lines = []
      for seg in segments:
        start_ts = _format_mmss(int(seg.start))
        end_ts = _format_mmss(int(seg.end))
        lines.append(f"[{start_ts} - {end_ts}] {seg.text.strip()}")
      transcript_text = "\n".join(lines)
      transcript_file.write_text(transcript_text, encoding="utf-8")
      print(
          f"[Claude Hazırlık] Ses dökümü tamamlandı ({len(lines)} konuşma"
          " bloğu)."
      )
    except ImportError:
      print(
          "[Bilgi] faster-whisper kurulu değil; yalnızca görsel kareler"
          " üzerinden analiz yapılacak."
      )
    except Exception as whisper_err:
      print(f"[Uyarı] Ses dökümü atlandı ({whisper_err}); görsellerle devam ediliyor.")

  return work_dir, existing_frames, transcript_text


def _sample_frames(frames: list[Path], max_frames: int) -> list[Path]:
  """Çok uzun videolarda kare sayısını eşit aralıklarla sınırlar."""
  if len(frames) <= max_frames:
    return frames
  step = len(frames) / max_frames
  return [frames[int(i * step)] for i in range(max_frames)]


def _run_via_claude_code_cli(
    token: str,
    work_dir: Path,
    frames: list[Path],
    transcript_text: str,
    prompt_text: str,
) -> str:
  """Yerel Claude Code CLI (claude -p) üzerinden abonelik/OAuth ile analiz yapar."""
  claude_bin = shutil.which("claude")
  if not claude_bin:
    raise RuntimeError(
        "Sistemde Claude Code CLI ('claude') bulunamadı. Terminalde 'npm"
        " install -g @anthropic-ai/claude-code' ile kurun veya Anthropic API"
        " Key (sk-ant-api...) girin."
    )

  sampled = _sample_frames(frames, max_frames=75)
  frame_list_str = "\n".join([f"- {f.as_posix()}" for f in sampled])

  task_file = work_dir / "claude_code_task.md"
  task_content = (
      f"{prompt_text}\n\n"
      "---\n"
      "### ANALİZ EDİLECEK VİDEO VERİLERİ\n"
      "1. **Görsel Kareler (Sol üst köşesinde SS:DD:SS gerçek zaman sayacı"
      " basılıdır):**\n"
      "Aşağıdaki görsel dosyalarını `Read` aracını kullanarak sırayla incele:\n"
      f"{frame_list_str}\n\n"
  )
  if transcript_text:
    task_content += (
        "2. **Videonun Zaman Damgalı Konuşma Dökümü (Transcript):**\n"
        f"{transcript_text}\n"
    )

  task_file.write_text(task_content, encoding="utf-8")

  env = os.environ.copy()
  env["PYTHONIOENCODING"] = "utf-8"

  if token.startswith("sk-ant-oat"):
    env["CLAUDE_CODE_OAUTH_TOKEN"] = token
    env.pop("ANTHROPIC_API_KEY", None)
    print(
        "[Claude Code] OAuth token (CLAUDE_CODE_OAUTH_TOKEN) ile başlatılıyor..."
    )
  elif token.startswith("sk-ant-api"):
    env["ANTHROPIC_API_KEY"] = token
    print("[Claude Code] API anahtarı ile başlatılıyor...")
  else:
    print("[Claude Code] Mevcut yerel 'claude login' oturumu kullanılıyor...")

  print(
      f"[Claude Code] {len(sampled)} görsel kare ve transkript Claude Code"
      " ajanına gönderildi, analiz bekleniyor..."
  )

  instruction = (
      f"'{task_file.as_posix()}' dosyasını oku. İçinde listelenen tüm görsel"
      " kareleri Read aracını kullanarak sırayla incele ve istenen analiz"
      " raporunu eksiksiz şekilde Türkçe Markdown formatında yaz. Sadece"
      " raporun kendisini çıktı ver."
  )

  res = subprocess.run(
      [claude_bin, "-p", instruction, "--allowedTools", "Read"],
      capture_output=True,
      text=True,
      encoding="utf-8",
      errors="replace",
      env=env,
  )

  if res.returncode != 0:
    err_detail = (res.stderr or res.stdout or "").strip()
    raise RuntimeError(
        f"Claude Code CLI hatası (kod {res.returncode}): {err_detail}"
    )

  return res.stdout.strip()


def _run_via_anthropic_api(
    api_key: str,
    frames: list[Path],
    transcript_text: str,
    prompt_text: str,
) -> str:
  """Doğrudan Anthropic Python SDK (Messages API) üzerinden Vision analizi yapar."""
  try:
    from anthropic import Anthropic
  except ImportError as exc:
    raise RuntimeError(
        "anthropic paketi kurulu değil. Terminalde 'pip install anthropic'"
        " çalıştırın."
    ) from exc

  client = Anthropic(api_key=api_key)
  sampled = _sample_frames(frames, max_frames=160)
  batch_size = 50
  batches = [
      sampled[i : i + batch_size] for i in range(0, len(sampled), batch_size)
  ]

  def _call_claude(content_blocks: list[dict]) -> str:
    last_err = None
    for model_name in CLAUDE_MODELS:
      try:
        msg = client.messages.create(
            model=model_name,
            max_tokens=4096,
            temperature=0.3,
            messages=[{"role": "user", "content": content_blocks}],
        )
        return "".join(
            block.text for block in msg.content if getattr(block, "text", None)
        )
      except Exception as e:
        last_err = e
        print(f"   [Uyarı] {model_name} yanıt vermedi ({e}), sonraki deneniyor...")
    raise last_err

  partial_outputs = []
  for b_idx, batch in enumerate(batches, 1):
    print(
        f"[Anthropic API] Görsel paket {b_idx}/{len(batches)} analiz ediliyor"
        f" ({len(batch)} kare)..."
    )
    blocks = []
    for img_path in batch:
      b64_data = base64.standard_b64encode(img_path.read_bytes()).decode(
          "utf-8"
      )
      blocks.append({
          "type": "image",
          "source": {
              "type": "base64",
              "media_type": "image/jpeg",
              "data": b64_data,
          },
      })

    text_instruction = prompt_text
    if len(batches) > 1:
      text_instruction += (
          f"\n\n[Not: Bu kareler videonun {b_idx}/{len(batches)}. zaman"
          " dilimine aittir. Her karenin sol üst köşesindeki SS:DD:SS sayacını"
          " baz alarak bu dilimin detaylı analizini çıkar.]"
      )
    if transcript_text:
      text_instruction += (
          "\n\n### Videonun Konuşma Dökümü (Transcript):\n"
          f"{transcript_text}"
      )

    blocks.append({"type": "text", "text": text_instruction})
    partial_outputs.append(_call_claude(blocks))

  if len(partial_outputs) == 1:
    return partial_outputs[0]

  print("[Anthropic API] Parça analizleri tek raporda birleştiriliyor...")
  merge_prompt = (
      f"{prompt_text}\n\n"
      "Aşağıda videonun ardışık zaman dilimlerinden çıkarılan ham analizler"
      " yer almaktadır. Bunları tekrarları temizleyerek ve tüm zaman"
      " damgalarını koruyarak tek bir bütünleşik rapora dönüştür:\n\n"
      + "\n\n---\n\n".join(partial_outputs)
  )
  return _call_claude([{"type": "text", "text": merge_prompt}])


def run_claude_video_analysis(
    token: str,
    media_source: str,
    prompt_text: str,
    use_cli_force: bool = False,
) -> str:
  """
    Token tipine göre otomatik yönlendirme yapar:
    - 'sk-ant-api...' -> Anthropic API (Vision)
    - 'sk-ant-oat...' veya 'CLI' -> Claude Code CLI (claude -p)
    """
  chunks = prepare_proxy_chunks(media_source, chunk_seconds=2700)
  chunk_reports = []

  for idx, (chunk_path, _) in enumerate(chunks, 1):
    print(f"[Claude] Bölüm {idx}/{len(chunks)} işleniyor: {chunk_path.name}")
    work_dir, frames, transcript_text = _extract_frames_and_transcript(
        chunk_path, frame_interval_sec=3
    )

    clean_token = token.strip()
    is_api_key = clean_token.startswith("sk-ant-api") and not use_cli_force

    if is_api_key:
      report = _run_via_anthropic_api(
          api_key=clean_token,
          frames=frames,
          transcript_text=transcript_text,
          prompt_text=prompt_text,
      )
    else:
      report = _run_via_claude_code_cli(
          token=clean_token,
          work_dir=work_dir,
          frames=frames,
          transcript_text=transcript_text,
          prompt_text=prompt_text,
      )
    chunk_reports.append(report)

  return "\n\n---\n\n".join(chunk_reports)