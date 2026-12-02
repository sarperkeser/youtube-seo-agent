import hashlib
import os
from pathlib import Path
from agents import CopywriterAgent, LoreAndTagAgent, VideoAnalystAgent, get_available_models
from dotenv import load_dotenv
from google import genai
from google.genai import types
from media_ingestor import prepare_proxy_chunks, upload_to_gemini
from schemas import SceneAnalysis

load_dotenv()


def pack_youtube_500_char_tags(tags: list[str]) -> str:
  """Etiket listesini tekrarları temizleyerek YouTube'un 500 karakter sınırına göre paketler."""
  seen = set()
  selected = []
  current_len = 0

  for tag in tags:
    clean_tag = tag.strip()
    lower_tag = clean_tag.lower()
    if not clean_tag or lower_tag in seen:
      continue

    added_len = len(clean_tag) + (1 if selected else 0)
    if current_len + added_len <= 500:
      seen.add(lower_tag)
      selected.append(clean_tag)
      current_len += added_len

  return ", ".join(selected)


def run_youtube_agent(source: str, game_name: str, episode_number: int):
  client = genai.Client(
      api_key=os.environ["GEMINI_API_KEY"],
      http_options=types.HttpOptions(api_version="v1beta"),
  )

  models = get_available_models(client)
  print(f"[Sistem] Aktif Gemini model sırası: {', '.join(models[:3])}")

  # Analiz önbelleği kontrolü (Video tekrar izlenip token harcanmasın)
  digest = hashlib.md5(source.encode("utf-8")).hexdigest()[:12]
  analysis_cache = Path("./proxy_cache") / f"analysis_{digest}.json"
  analysis_cache.parent.mkdir(exist_ok=True)

  if analysis_cache.exists():
    print(
        "[1-2/4 Önbellek] Daha önce çıkarılan video analizi kullanılıyor:"
        f" {analysis_cache.name}"
    )
    scene_analysis = SceneAnalysis.model_validate_json(
        analysis_cache.read_text(encoding="utf-8")
    )
  else:
    chunks = prepare_proxy_chunks(source, chunk_seconds=2700)
    analyst = VideoAnalystAgent(client, models=models)
    chunk_analyses = []

    total_parts = len(chunks)
    for idx, (chunk_path, offset_sec) in enumerate(chunks, 1):
      uploaded_file = None
      try:
        uploaded_file = upload_to_gemini(client, chunk_path)
        analysis = analyst.analyze_chunk(
            uploaded_file=uploaded_file,
            game_name=game_name,
            episode_number=episode_number,
            part_index=idx,
            total_parts=total_parts,
            offset_seconds=offset_sec,
        )
        chunk_analyses.append(analysis)
      finally:
        if uploaded_file:
          client.files.delete(name=uploaded_file.name)

    scene_analysis = analyst.merge_analyses(chunk_analyses)
    analysis_cache.write_text(
        scene_analysis.model_dump_json(indent=2), encoding="utf-8"
    )
    print(
        "[2/4 VideoAnalyst] Video analizi önbelleğe kaydedildi:"
        f" {analysis_cache.name}"
    )

  # 3. Terim Doğrulama & Etiket Araştırması
  lore_agent = LoreAndTagAgent(client, models=models)
  lore_and_tags = lore_agent.run(scene_analysis, game_name, episode_number)

  # 4. 5 Başlık, 5 Açıklama ve Etiket Üretimi
  copywriter = CopywriterAgent(client, models=models)
  package = copywriter.run(
      scene_analysis, lore_and_tags, game_name, episode_number
  )

  # Çıktıyı Markdown dosyasına kaydet
  safe_game = "".join(c if c.isalnum() else "_" for c in game_name).strip("_")
  out_file = Path(f"output_{safe_game}_Bolum_{episode_number}.md")

  yt_500_tags = pack_youtube_500_char_tags(package.all_tags)
  all_tags_str = ", ".join(package.all_tags)

  md_lines = [
      f"# {game_name} - Bölüm {episode_number} | YouTube Metadata Paketi\n",
      "## 1. 5 Farklı Başlık Örneği\n",
  ]
  for idx, t in enumerate(package.titles, 1):
    md_lines.append(f"### Seçenek {idx} ({t.angle})\n`{t.title}`\n")

  md_lines.append("\n---\n## 2. 5 Farklı Açıklama Örneği\n")
  for idx, d in enumerate(package.descriptions, 1):
    md_lines.append(
        f"### Açıklama {idx}: {d.style}\n```text\n{d.body}\n```\n"
    )

  md_lines.append("\n---\n## 3. Etiketler\n")
  md_lines.append(
      f"### YouTube Studio 500 Karakter Sınırına Hazır Blok ({len(yt_500_tags)}/500 karakter)\n```text\n{yt_500_tags}\n```\n"
  )
  md_lines.append(
      f"### Yazılabilecek Tüm Etiketler Havuzu ({len(package.all_tags)} etiket)\n```text\n{all_tags_str}\n```\n"
  )

  out_file.write_text("\n".join(md_lines), encoding="utf-8")
  print(f"\nTamamlandı! Tüm çıktılar kaydedildi: {out_file.resolve()}")


if __name__ == "__main__":
  run_youtube_agent(
      source="https://www.youtube.com/watch?v=ZThP-teCFaE",
      game_name="Warhammer 40,000: Rogue Trader",
      episode_number=20,
  )